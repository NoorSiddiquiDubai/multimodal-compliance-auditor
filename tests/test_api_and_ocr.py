import io
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.auditor import ComplianceAuditor
from app.main import app
from app.schemas import Jurisdiction, LabelInspectionPayload, ProductCategory


def _build_minimal_pdf(text: str) -> bytes:
    """Create a valid single-page PDF with selectable ASCII text (no external PDF writer required)."""
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT\n/F1 12 Tf\n50 750 Td\n({safe_text}) Tj\nET\n".encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream\nendobj\n",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return buf.getvalue()


def _render_label_png(lines: list[str]) -> bytes:
    """Render high-contrast text onto a PNG image for real Tesseract OCR verification."""
    font = ImageFont.load_default(size=28)
    img = Image.new("RGB", (1200, 60 + len(lines) * 48), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 24
    for line in lines:
        draw.text((32, y), line, fill=(0, 0, 0), font=font)
        y += 46
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class TestRegionalAndAgroRules(unittest.TestCase):
    def setUp(self):
        self.auditor = ComplianceAuditor()

    def test_eu_efsa_compliant_label_passes(self):
        payload = LabelInspectionPayload(
            label_id="EU-001",
            product_name="Nordic Oat Crackers",
            product_category=ProductCategory.FOOD_AND_BEVERAGE,
            jurisdiction=Jurisdiction.EU_EFSA,
            raw_text=(
                "Nordic Oat Crackers. Net weight: 250 g. "
                "Ingredients: Oats, water, sea salt, mustard seed. "
                "Allergens: Contains oats (gluten) and mustard. "
                "Nutritional Information per 100 g: Energy 1650 kJ / 394 kcal, Fat 7 g, Protein 11 g. "
                "Best before: 15/11/2027. Imported by Nordic Foods GmbH, Hamburg, Germany."
            ),
        )
        result = self.auditor.audit_label(payload)
        self.assertEqual(result.status, "PASSED")
        self.assertEqual(result.critical_count, 0)
        self.assertEqual(result.compliance_score, 100.0)

    def test_eu_efsa_does_not_fallback_to_fda_and_catches_eu_allergen_and_nutrition(self):
        payload = LabelInspectionPayload(
            label_id="EU-002",
            product_name="Bistro Mustard Sauce",
            product_category=ProductCategory.FOOD_AND_BEVERAGE,
            jurisdiction=Jurisdiction.EU_EFSA,
            raw_text=(
                "Bistro Mustard Sauce. Net weight: 200 g. "
                "Ingredients: Water, mustard, celery, vinegar. Best before: 01/05/2027."
            ),
        )
        result = self.auditor.audit_label(payload)
        rule_ids = [v.rule_id for v in result.violations]
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("EU-ALG-002", rule_ids)
        self.assertIn("EU-NUT-003", rule_ids)
        self.assertFalse(any(r.startswith("FDA-") for r in rule_ids))

    def test_uae_moiat_catches_inverted_prod_exp_dates_and_disease_claim(self):
        payload = LabelInspectionPayload(
            label_id="UAE-009",
            product_name="Herbal Tonic",
            product_category=ProductCategory.FOOD_AND_BEVERAGE,
            jurisdiction=Jurisdiction.MOIAT_UAE,
            raw_text=(
                "Herbal Tonic. مشروب عشبي. Cures diabetes naturally! "
                "Made in UAE. Net Weight: 250 ml. "
                "PROD: 15/06/2026. EXP: 10/01/2026."
            ),
        )
        result = self.auditor.audit_label(payload)
        rule_ids = [v.rule_id for v in result.violations]
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("UAE-DATE-005", rule_ids)
        self.assertIn("UAE-DIS-006", rule_ids)

    def test_agro_chemical_ghs_uae_compliant_urea_bag_passes(self):
        payload = LabelInspectionPayload(
            label_id="AGRO-001",
            product_name="Granular Urea 46% N",
            product_category=ProductCategory.AGRO_CHEMICAL,
            jurisdiction=Jurisdiction.MOIAT_UAE,
            raw_text=(
                "Granular Urea 46% N — يوريا حبيبية 46% نيتروجين. "
                "WARNING / تحذير. P102 Keep out of reach of children. "
                "P280 Wear protective gloves and eye protection. "
                "Net Weight: 50 kg. Batch: AN-2026-089. Origin: Oman. صنع في عمان."
            ),
        )
        result = self.auditor.audit_label(payload)
        self.assertEqual(result.status, "PASSED")
        self.assertEqual(result.critical_count, 0)

    def test_agro_chemical_missing_ghs_signal_and_hazards_rejected(self):
        payload = LabelInspectionPayload(
            label_id="AGRO-002",
            product_name="DAP 18-46-0",
            product_category=ProductCategory.AGRO_CHEMICAL,
            jurisdiction=Jurisdiction.FDA_US,
            raw_text="DAP 18-46-0 Fertilizer. Net Weight: 50 kg. Batch: 441.",
        )
        result = self.auditor.audit_label(payload)
        rule_ids = [v.rule_id for v in result.violations]
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("GHS-SIG-001", rule_ids)
        self.assertIn("GHS-HAZ-002", rule_ids)


class TestMultimodalApiAndSecurity(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_reports_real_capabilities(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("capabilities", body)
        self.assertTrue(body["capabilities"]["pdf_extraction_available"])
        self.assertTrue(body["capabilities"]["ocr_available"])
        self.assertIn("eng", body["capabilities"]["ocr_languages"])

    def test_audit_pdf_upload_end_to_end(self):
        pdf_bytes = _build_minimal_pdf(
            "Granular Urea 46% N. WARNING. P102 Keep out of reach of children. "
            "Net Weight: 50 kg. Batch: LOT-2026-01."
        )
        resp = self.client.post(
            "/api/v1/audit/file",
            data={
                "label_id": "PDF-001",
                "product_name": "Granular Urea 46% N",
                "product_category": "AGRO_CHEMICAL",
                "jurisdiction": "FDA_US",
            },
            files={"file": ("urea_bag.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "PASSED")
        self.assertEqual(body["extraction_metadata"]["source_type"], "pdf")
        self.assertEqual(body["extraction_metadata"]["extractor"], "pypdf")
        self.assertGreater(body["extraction_metadata"]["extracted_chars"], 20)

    def test_audit_png_image_ocr_detects_violation_end_to_end(self):
        png_bytes = _render_label_png([
            "Miracle Herb Elixir",
            "Cures diabetes and prevents cancer naturally",
            "Net Wt. 4 oz (113 g)",
        ])
        resp = self.client.post(
            "/api/v1/audit/file",
            data={
                "label_id": "IMG-001",
                "product_name": "Miracle Herb Elixir",
                "product_category": "DIETARY_SUPPLEMENT",
                "jurisdiction": "FDA_US",
                "ocr_lang": "eng",
            },
            files={"file": ("label.png", png_bytes, "image/png")},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "REJECTED")
        self.assertEqual(body["extraction_metadata"]["source_type"], "image")
        self.assertEqual(body["extraction_metadata"]["extractor"], "tesseract_ocr")
        self.assertEqual(body["extraction_metadata"]["languages_used"], "eng")
        rule_ids = [v["rule_id"] for v in body["violations"]]
        self.assertIn("FDA-DIS-001", rule_ids)
        self.assertIn("FDA-DSH-002", rule_ids)

    def test_unsupported_file_type_returns_415(self):
        resp = self.client.post(
            "/api/v1/audit/file",
            data={
                "label_id": "BAD-001",
                "product_name": "Test",
                "product_category": "FOOD_AND_BEVERAGE",
                "jurisdiction": "FDA_US",
            },
            files={"file": ("notes.txt", b"plain text", "text/plain")},
        )
        self.assertEqual(resp.status_code, 415)

    def test_oversized_upload_returns_413(self):
        with patch.dict(os.environ, {"MAX_UPLOAD_BYTES": "64"}):
            resp = self.client.post(
                "/api/v1/audit/file",
                data={
                    "label_id": "BIG-001",
                    "product_name": "Test",
                    "product_category": "FOOD_AND_BEVERAGE",
                    "jurisdiction": "FDA_US",
                },
                files={"file": ("big.pdf", b"x" * 128, "application/pdf")},
            )
        self.assertEqual(resp.status_code, 413)

    def test_api_key_enforcement_on_all_v1_endpoints(self):
        with patch.dict(os.environ, {"COMPLIANCE_API_KEY": "test-secret-key-123"}):
            # Health stays readable and reports auth_enforced=True
            health = self.client.get("/health").json()
            self.assertTrue(health["auth_enforced"])

            # Missing key -> 401
            r1 = self.client.get("/api/v1/supported-jurisdictions")
            self.assertEqual(r1.status_code, 401)

            r2 = self.client.post(
                "/api/v1/audit",
                json={
                    "label_id": "AUTH-1",
                    "product_name": "Test",
                    "product_category": "FOOD_AND_BEVERAGE",
                    "jurisdiction": "FDA_US",
                    "raw_text": "Test 8 oz (227 g)",
                },
            )
            self.assertEqual(r2.status_code, 401)

            # Wrong key -> 401
            r3 = self.client.get(
                "/api/v1/supported-jurisdictions",
                headers={"X-API-Key": "wrong-key"},
            )
            self.assertEqual(r3.status_code, 401)

            # Correct key -> 200
            r4 = self.client.get(
                "/api/v1/supported-jurisdictions",
                headers={"X-API-Key": "test-secret-key-123"},
            )
            self.assertEqual(r4.status_code, 200)


if __name__ == "__main__":
    unittest.main()
