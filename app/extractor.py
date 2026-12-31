import io
import os
import shutil
from typing import Dict, List, Optional, Tuple

from app.schemas import ExtractionMetadata

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

try:
    from PIL import Image, UnidentifiedImageError
except ImportError:  # pragma: no cover
    Image = None
    UnidentifiedImageError = Exception

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None

SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
SUPPORTED_PDF_EXTENSIONS = {".pdf"}
SUPPORTED_IMAGE_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/tiff",
    "image/bmp",
}
SUPPORTED_PDF_MIME_TYPES = {"application/pdf"}


class ExtractionError(Exception):
    """Explicit, non-silent extraction error with an HTTP status code."""

    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def get_extractor_capabilities() -> Dict[str, object]:
    """Inspect real runtime extraction dependencies without hardcoding success."""
    tesseract_bin = shutil.which("tesseract")
    ocr_languages: List[str] = []
    ocr_available = False

    if tesseract_bin and pytesseract is not None and Image is not None:
        try:
            ocr_languages = sorted(pytesseract.get_languages(config=""))
            ocr_available = True
        except Exception:
            ocr_available = False

    return {
        "pdf_extraction_available": PdfReader is not None,
        "ocr_available": ocr_available,
        "ocr_languages": ocr_languages,
        "supported_extensions": sorted(SUPPORTED_IMAGE_EXTENSIONS | SUPPORTED_PDF_EXTENSIONS),
    }


def extract_text_from_pdf(data: bytes, filename: str) -> Tuple[str, ExtractionMetadata]:
    if PdfReader is None:
        raise ExtractionError(
            "PDF extraction unavailable: install 'pypdf' to audit PDF label artwork.",
            status_code=503,
        )

    try:
        reader = PdfReader(io.BytesIO(data))
        pages_text = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise ExtractionError(f"Failed to parse PDF '{filename}': {exc}", status_code=422) from exc

    extracted = "\n".join(part for part in pages_text if part).strip()
    if not extracted:
        raise ExtractionError(
            f"No selectable text layer found in PDF '{filename}'. Upload a high-resolution PNG/JPG image for OCR.",
            status_code=422,
        )

    metadata = ExtractionMetadata(
        source_type="pdf",
        extractor="pypdf",
        filename=filename,
        languages_used=None,
        extracted_chars=len(extracted),
    )
    return extracted, metadata


def extract_text_from_image(
    data: bytes,
    filename: str,
    lang: str = "eng+ara",
) -> Tuple[str, ExtractionMetadata]:
    if Image is None or pytesseract is None:
        raise ExtractionError(
            "Image OCR unavailable: install 'Pillow' and 'pytesseract'.",
            status_code=503,
        )

    if not shutil.which("tesseract"):
        raise ExtractionError(
            "Image OCR unavailable: system binary 'tesseract' is not installed.",
            status_code=503,
        )

    warnings: List[str] = []
    available_langs = set(pytesseract.get_languages(config=""))
    requested_langs = [part.strip() for part in lang.split("+") if part.strip()]
    usable_langs = [part for part in requested_langs if part in available_langs]
    missing_langs = [part for part in requested_langs if part not in available_langs]

    if not usable_langs:
        raise ExtractionError(
            f"Requested OCR language pack(s) '{lang}' not installed. Available: {sorted(available_langs)}.",
            status_code=503,
        )

    if missing_langs:
        warnings.append(
            f"OCR language pack(s) not installed and skipped: {', '.join(missing_langs)}"
        )

    effective_lang = "+".join(usable_langs)

    try:
        image = Image.open(io.BytesIO(data))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        extracted = pytesseract.image_to_string(image, lang=effective_lang).strip()
    except UnidentifiedImageError as exc:
        raise ExtractionError(f"Invalid or corrupted image file '{filename}'.", status_code=422) from exc
    except Exception as exc:
        raise ExtractionError(f"OCR extraction failed for '{filename}': {exc}", status_code=500) from exc

    if not extracted:
        raise ExtractionError(
            f"OCR extracted 0 characters from '{filename}'. Provide a clearer label image.",
            status_code=422,
        )

    metadata = ExtractionMetadata(
        source_type="image",
        extractor="tesseract_ocr",
        filename=filename,
        languages_used=effective_lang,
        extracted_chars=len(extracted),
        warnings=warnings,
    )
    return extracted, metadata


def extract_label_text(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
    ocr_lang: str = "eng+ara",
) -> Tuple[str, ExtractionMetadata]:
    if not data:
        raise ExtractionError("Uploaded file is empty.", status_code=400)

    ext = os.path.splitext((filename or "").lower())[1]
    mime = (content_type or "").lower().split(";")[0].strip()

    if ext in SUPPORTED_PDF_EXTENSIONS or mime in SUPPORTED_PDF_MIME_TYPES:
        return extract_text_from_pdf(data, filename or "label.pdf")

    if ext in SUPPORTED_IMAGE_EXTENSIONS or mime in SUPPORTED_IMAGE_MIME_TYPES:
        return extract_text_from_image(data, filename or "label.png", lang=ocr_lang)

    raise ExtractionError(
        f"Unsupported file type '{ext or mime or 'unknown'}'. Supported: PDF, PNG, JPG, WEBP, TIFF, BMP.",
        status_code=415,
    )
