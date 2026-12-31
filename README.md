# Multimodal Regulatory Packaging & Label Compliance Auditor
### Deterministic Vision & Rules Engine for FDA (21 CFR) and UAE MoIAT Standards

[![CI](https://github.com/NoorSiddiquiDubai/multimodal-compliance-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/NoorSiddiquiDubai/multimodal-compliance-auditor/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110.0-009688.svg)]()
[![Pydantic v2](https://img.shields.io/badge/Pydantic-v2.6-E92063.svg)]()
[![Docker Ready](https://img.shields.io/badge/Docker-Containerized-2496ED.svg)]()
[![Architect](https://img.shields.io/badge/Architect-Noor%20Siddiqui-0A66C2.svg)](https://linktr.ee/noorsiddiqui)

---

## 🏛️ Executive Summary

Product recall, customs seizure, and FDA warning letters cost wellness, supplement, and CPG manufacturers hundreds of thousands of dollars each year. Generic LLMs cannot be trusted with regulatory enforcement because they hallucinate permissive interpretations and cannot produce auditable, deterministic citations.

The **Multimodal Regulatory Packaging & Label Compliance Auditor** solves this with a two-tier hybrid architecture:
1. **Multimodal Extraction Layer:** Ingests vector packaging artwork (PDF, PNG, JPG), extracting layout hierarchies, text tokens, and panel regions.
2. **Deterministic Regulatory Engine:** Evaluates extracted tokens against hardcoded statutory requirements under **US FDA 21 CFR Part 101** and **UAE MoIAT GSO 9:2013**, generating cryptographically verifiable SHA-256 compliance audit certificates.

---

## 📐 System Architecture

```mermaid
flowchart TD
    A["Packaging Artwork (PDF / PNG)"] --> B["Multimodal Extraction Layer"]
    B --> C["Token & Layout Normalizer"]
    C --> D{"Jurisdiction Router"}
    
    D -->|FDA_US| E["FDA 21 CFR Engine"]
    D -->|MOIAT_UAE| F["UAE MoIAT / GSO Engine"]
    
    subgraph "FDA Ruleset"
        E --> E1["21 CFR §101.93 Disease Claims Check"]
        E --> E2["21 CFR §101.93 DSHEA Disclaimer Check"]
        E --> E3["21 CFR §101.105 Dual Unit Net Wt Check"]
        E --> E4["FALCPA / FASTER 9 Allergens Check"]
    end
    
    subgraph "MoIAT Ruleset"
        F --> F1["GSO 9:2013 Clause 4.1 Arabic Translation"]
        F --> F2["GSO 150-1 DD/MM/YYYY Expiry Standards"]
        F --> F3["GSO 9:2013 Clause 4.5 Country of Origin"]
    end
    
    E1 & E2 & E3 & E4 & F1 & F2 & F3 --> G["Scoring & Violation Aggregator"]
    G --> H["Cryptographic SHA-256 Audit Hasher"]
    H --> I["Audit Certificate & Compliance Report"]
```

---

## ⚖️ Regulatory Standards Enforced

### 1. United States — FDA 21 CFR Part 101
* **§101.93(g) Disease Claims Prohibition:** Instant critical rejection on unauthorized curative, mitigation, or diagnostic disease claims.
* **§101.93(c) Mandatory DSHEA Disclaimer:** Enforces verbatim inclusion of the DSHEA statutory disclaimer for all dietary supplements.
* **§101.105 Net Quantity of Contents:** Enforces dual-unit declaration (US Customary ounces/pounds + Metric grams/milliliters) in the bottom 30% of the Primary Display Panel (PDP).
* **FALCPA & FASTER Act Allergen Disclosure:** Validates declaration of major food allergens (`milk`, `egg`, `peanuts`, `tree nuts`, `wheat`, `fish`, `crustacean shellfish`, `soy`, and `sesame`).

### 2. United Arab Emirates — MoIAT & GSO Standards
* **GSO 9:2013 Clause 4.1 Arabic Language Mandate:** Automatic critical rejection if Arabic translation is omitted from consumer-facing packaging.
* **GSO 150-1 Production & Expiry Stamping:** Strict Day/Month/Year (`DD/MM/YYYY`) calendar formatting plus chronological `EXP > PROD` validation.
* **GSO 9:2013 Clause 4.4–4.5 Net Weight, Origin & Importer:** Validates metric units, Country of Origin, and local UAE importer identification, plus Dubai Municipality (Montaji) medical claim restrictions.

### 3. European Union — EFSA & Regulation (EU) No 1169/2011
* **Art. 7(3) & EC 1924/2006:** Prohibits unauthorized medicinal or disease-treatment claims.
* **Art. 21 & Annex II:** Validates explicit declaration of the 14 mandatory EU food allergens (including celery, mustard, lupin, molluscs, and sulphites).
* **Art. 23, 24, 30 & 9(1)(h):** Checks mandatory nutrition table (`kJ`/`kcal`), metric net quantity, durability date, and EU Food Business Operator (FBO) identity.

### 4. B2B Agro-Chemical & Fertilizer Export Packaging — UN GHS Rev. 10
* **Signal Words & H/P Statements:** Enforces `DANGER`/`WARNING` (plus Arabic `خطر`/`تحذير` for UAE shipments) and GHS hazard/precautionary statements.
* **Trade & Traceability:** Validates NPK / chemical composition, bulk metric net weight (`kg`/`MT`), and Batch/Lot COA traceability.

---

## 🔒 Cryptographic Audit Trail

Every audit run produces a deterministic SHA-256 fingerprint:
$$\text{Audit Hash} = \text{SHA256}(\text{audit\_id} \mathbin{\Vert} \text{label\_id} \mathbin{\Vert} \text{product\_category} \mathbin{\Vert} \text{source\_type} \mathbin{\Vert} \text{timestamp} \mathbin{\Vert} \text{status} \mathbin{\Vert} \text{violations\_fingerprint})$$

This prevents post-audit tampering and gives quality assurance teams, customs brokers, and legal counsel an immutable verification token.

---

## How to Run

### Install dependencies
```bash
# System OCR engine (English + Arabic packs) for image label auditing
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara

pip install -r requirements.txt
```

### Run tests
```bash
pytest -v --tb=short
```

### Run the API locally
```bash
# Optional: enforce X-API-Key authentication on all /api/v1/* endpoints
export COMPLIANCE_API_KEY="your-secret-key"
export CORS_ALLOW_ORIGINS="http://localhost:3000"

uvicorn app.main:app --reload --port 8000
```
Open API docs: `http://localhost:8000/docs`

### Audit an Image or PDF Label (`POST /api/v1/audit/file`)
```bash
curl -X POST http://localhost:8000/api/v1/audit/file \
  -H "X-API-Key: your-secret-key" \
  -F "file=@label.png" \
  -F "label_id=LBL-100" \
  -F "product_name=Granular Urea 46% N" \
  -F "product_category=AGRO_CHEMICAL" \
  -F "jurisdiction=MOIAT_UAE" \
  -F "ocr_lang=eng+ara"
```

### Run with Docker
```bash
docker compose up --build -d
```

---

## Enterprise Inquiries & Production Deployment

For enterprise integrations, bespoke ruleset engineering, and high-throughput label inspection pipelines:
* **Architect:** Noor Siddiqui (AI Innovation Leader · Founder, IZN AI · Director, Agro National)
* **Master Profile & Direct Bookings:** [linktr.ee/noorsiddiqui](https://linktr.ee/noorsiddiqui)
* **Fixed-Price Service Package:** Available via [linktr.ee/noorsiddiqui](https://linktr.ee/noorsiddiqui)
