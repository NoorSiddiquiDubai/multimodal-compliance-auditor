from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from app.auditor import ComplianceAuditor
from app.extractor import (
    ExtractionError,
    extract_label_text,
    get_extractor_capabilities,
)
from app.schemas import (
    AuditResult,
    Jurisdiction,
    LabelInspectionPayload,
    ProductCategory,
)
from app.security import (
    get_cors_origins,
    get_max_upload_bytes,
    is_auth_enforced,
    verify_api_key,
)

app = FastAPI(
    title="Multimodal Regulatory Packaging & Label Compliance Auditor",
    description=(
        "Automated, deterministic label compliance verification for FDA 21 CFR, "
        "UAE MoIAT, EU EFSA (Reg 1169/2011), and UN GHS Agro-Chemical standards — "
        "supporting direct text, PDF, and image OCR inputs."
    ),
    version="2.0.0",
)

cors_origins = get_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials="*" not in cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)

auditor = ComplianceAuditor()


@app.get("/health", tags=["System"])
def health_check():
    capabilities = get_extractor_capabilities()
    return {
        "status": "ok",
        "service": "multimodal-compliance-auditor",
        "engine_version": "2.0.0",
        "auth_enforced": is_auth_enforced(),
        "capabilities": capabilities,
    }


@app.get(
    "/api/v1/supported-jurisdictions",
    tags=["Metadata"],
    dependencies=[Depends(verify_api_key)],
)
def get_jurisdictions():
    capabilities = get_extractor_capabilities()
    return {
        "supported_jurisdictions": [j.value for j in Jurisdiction],
        "supported_categories": [c.value for c in ProductCategory],
        "supported_file_extensions": capabilities["supported_extensions"],
        "ocr_available": capabilities["ocr_available"],
        "ocr_languages": capabilities["ocr_languages"],
    }


@app.post(
    "/api/v1/audit",
    response_model=AuditResult,
    status_code=status.HTTP_200_OK,
    tags=["Compliance Audit"],
    dependencies=[Depends(verify_api_key)],
)
def audit_packaging_label(payload: LabelInspectionPayload):
    try:
        return auditor.audit_label(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Auditing failure: {exc}",
        ) from exc


@app.post(
    "/api/v1/audit/file",
    response_model=AuditResult,
    status_code=status.HTTP_200_OK,
    tags=["Compliance Audit"],
    dependencies=[Depends(verify_api_key)],
)
async def audit_packaging_file(
    file: UploadFile = File(..., description="Label artwork image (PNG/JPG/WEBP/TIFF) or PDF"),
    label_id: str = Form(...),
    product_name: str = Form(...),
    product_category: ProductCategory = Form(...),
    jurisdiction: Jurisdiction = Form(default=Jurisdiction.FDA_US),
    ocr_lang: str = Form(default="eng+ara"),
):
    max_bytes = get_max_upload_bytes()
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes.",
        )

    try:
        extracted_text, extraction_metadata = extract_label_text(
            data=data,
            filename=file.filename or "upload",
            content_type=file.content_type,
            ocr_lang=ocr_lang,
        )
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    payload = LabelInspectionPayload(
        label_id=label_id,
        product_name=product_name,
        product_category=product_category,
        jurisdiction=jurisdiction,
        raw_text=extracted_text,
        extraction_metadata=extraction_metadata,
    )
    return auditor.audit_label(payload)
