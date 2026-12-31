import hashlib
import json
import uuid
from datetime import datetime, timezone

from app.rule_engine import RegulatoryRuleEngine
from app.schemas import (
    AuditResult,
    ExtractionMetadata,
    Jurisdiction,
    LabelInspectionPayload,
    ProductCategory,
    Severity,
)


class ComplianceAuditor:
    def __init__(self):
        self.engine = RegulatoryRuleEngine()

    def audit_label(self, payload: LabelInspectionPayload) -> AuditResult:
        audit_id = f"AUD-{uuid.uuid4().hex[:8].upper()}"
        timestamp = datetime.now(timezone.utc).isoformat()

        # Route explicitly by product category and jurisdiction (never silently fall back)
        if payload.product_category == ProductCategory.AGRO_CHEMICAL:
            violations = self.engine.evaluate_agro_ghs(payload)
        elif payload.jurisdiction == Jurisdiction.FDA_US:
            violations = self.engine.evaluate_fda(payload)
        elif payload.jurisdiction == Jurisdiction.MOIAT_UAE:
            violations = self.engine.evaluate_moiat_uae(payload)
        elif payload.jurisdiction == Jurisdiction.EU_EFSA:
            violations = self.engine.evaluate_eu_efsa(payload)
        else:
            raise ValueError(f"Unsupported jurisdiction: {payload.jurisdiction}")

        critical_count = sum(1 for v in violations if v.severity == Severity.CRITICAL)
        warning_count = sum(1 for v in violations if v.severity == Severity.WARNING)
        advisory_count = sum(1 for v in violations if v.severity == Severity.ADVISORY)

        penalty = (critical_count * 35.0) + (warning_count * 15.0) + (advisory_count * 5.0)
        score = max(0.0, 100.0 - penalty)

        if critical_count > 0:
            status = "REJECTED"
        elif score >= 85.0:
            status = "PASSED"
        else:
            status = "FLAGGED"

        extraction_metadata = payload.extraction_metadata or ExtractionMetadata(
            source_type="text",
            extractor="direct_text",
            filename=None,
            languages_used=None,
            extracted_chars=len(payload.raw_text),
        )

        # Cryptographic Audit Proof (SHA-256)
        proof_payload = {
            "audit_id": audit_id,
            "label_id": payload.label_id,
            "product_name": payload.product_name,
            "product_category": payload.product_category.value,
            "jurisdiction": payload.jurisdiction.value,
            "source_type": extraction_metadata.source_type,
            "timestamp": timestamp,
            "status": status,
            "violations_fingerprint": [f"{v.rule_id}:{v.severity.value}" for v in violations],
        }
        proof_str = json.dumps(proof_payload, sort_keys=True)
        audit_hash = hashlib.sha256(proof_str.encode("utf-8")).hexdigest()

        return AuditResult(
            audit_id=audit_id,
            label_id=payload.label_id,
            jurisdiction=payload.jurisdiction,
            product_name=payload.product_name,
            product_category=payload.product_category,
            timestamp=timestamp,
            compliance_score=score,
            status=status,
            violations_count=len(violations),
            critical_count=critical_count,
            violations=violations,
            cryptographic_audit_hash=audit_hash,
            extraction_metadata=extraction_metadata,
        )
