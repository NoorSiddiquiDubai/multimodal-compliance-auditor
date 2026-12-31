import re
from typing import List

from app.schemas import (
    AuditViolation,
    Jurisdiction,
    LabelInspectionPayload,
    ProductCategory,
    Severity,
)

# EU Regulation (EU) No 1169/2011 Annex II — 14 Mandatory Allergens
MAJOR_ALLERGENS_EU = [
    "gluten", "wheat", "rye", "barley", "oats",
    "crustaceans", "crustacean", "shellfish",
    "egg", "eggs",
    "fish",
    "peanut", "peanuts",
    "soy", "soya", "soybean", "soybeans",
    "milk", "lactose",
    "almond", "hazelnut", "walnut", "cashew", "pecan", "pistachio", "macadamia", "tree nut", "tree nuts",
    "celery",
    "mustard",
    "sesame",
    "sulphite", "sulphites", "sulfite", "sulfites", "sulphur dioxide", "sulfur dioxide",
    "lupin",
    "mollusc", "molluscs", "mollusk", "mollusks",
]

EU_UNAUTHORIZED_DISEASE_CLAIMS = [
    r"\bcures?\b",
    r"\btreats?\b",
    r"\bprevents?\s+(?:cancer|diabetes|alzheimer|heart disease|hypertension|stroke)\b",
    r"\beradicates?\b",
    r"\bmedicinal\s+cure\b",
]


def evaluate_eu_efsa(payload: LabelInspectionPayload) -> List[AuditViolation]:
    """Deterministic checks for EU Regulation (EU) No 1169/2011 & EC 1924/2006."""
    violations: List[AuditViolation] = []
    text_lower = payload.raw_text.lower()

    # 1. Prohibited medicinal / disease prevention claims (Reg 1169/2011 Art. 7(3))
    for pattern in EU_UNAUTHORIZED_DISEASE_CLAIMS:
        match = re.search(pattern, text_lower, re.IGNORECASE)
        if match:
            violations.append(
                AuditViolation(
                    rule_id="EU-CLM-001",
                    regulatory_clause="EU Reg 1169/2011 Art. 7(3) & EC 1924/2006",
                    severity=Severity.CRITICAL,
                    detected_issue="Prohibited medicinal or disease-treatment claim detected on EU food/supplement label.",
                    snippet=match.group(0),
                    remediation_recommendation=(
                        "Remove disease-cure or prevention claims. Only EFSA-authorized health claims "
                        "may appear on EU consumer packaging."
                    ),
                )
            )

    # 2. Annex II Allergen declaration (Reg 1169/2011 Art. 21)
    detected_allergens = [
        allergen
        for allergen in MAJOR_ALLERGENS_EU
        if re.search(r"\b" + re.escape(allergen) + r"\b", text_lower)
    ]
    has_allergen_marker = any(
        marker in text_lower for marker in ("allergen", "contains:", "contains ")
    ) or any(f"({a})" in text_lower for a in detected_allergens)

    if detected_allergens and not has_allergen_marker:
        violations.append(
            AuditViolation(
                rule_id="EU-ALG-002",
                regulatory_clause="EU Reg 1169/2011 Art. 21 & Annex II",
                severity=Severity.CRITICAL,
                detected_issue=(
                    f"EU Annex II allergen(s) ({', '.join(detected_allergens)}) found without clear "
                    "allergen emphasis or 'Allergens:' / 'Contains:' declaration."
                ),
                snippet=", ".join(detected_allergens),
                remediation_recommendation=(
                    "Emphasize Annex II allergens in the ingredients list and include an explicit "
                    "'Allergens:' or 'Contains:' notice."
                ),
            )
        )

    # 3. Mandatory Nutrition Declaration for food & supplements (Reg 1169/2011 Art. 30)
    if payload.product_category in (
        ProductCategory.FOOD_AND_BEVERAGE,
        ProductCategory.DIETARY_SUPPLEMENT,
    ):
        has_energy = bool(re.search(r"\b(?:energy|kj|kcal|nutrition(?:al)?\s+(?:facts|information|values))\b", text_lower))
        if not has_energy:
            violations.append(
                AuditViolation(
                    rule_id="EU-NUT-003",
                    regulatory_clause="EU Reg 1169/2011 Art. 30",
                    severity=Severity.CRITICAL,
                    detected_issue="Mandatory nutrition declaration (Energy in kJ/kcal) was not detected.",
                    snippet=None,
                    remediation_recommendation=(
                        "Include the mandatory EU nutrition table declaring Energy (kJ/kcal), Fat, "
                        "Saturates, Carbohydrate, Sugars, Protein, and Salt per 100 g/100 ml."
                    ),
                )
            )

    # 4. Metric Net Quantity (Reg 1169/2011 Art. 23)
    has_metric = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:g|kg|ml|cl|l|litres?|liters?)\b", text_lower))
    if not has_metric:
        violations.append(
            AuditViolation(
                rule_id="EU-NET-004",
                regulatory_clause="EU Reg 1169/2011 Art. 23",
                severity=Severity.WARNING,
                detected_issue="Net quantity in metric units (g, kg, ml, l) was not detected.",
                snippet=None,
                remediation_recommendation="Declare net quantity clearly in metric units (e.g., '250 g' or '500 ml').",
            )
        )

    # 5. Minimum Durability / Use-By Date (Reg 1169/2011 Art. 24)
    has_date = bool(
        re.search(r"\b(?:best\s+before|use\s+by|exp(?:iry)?)\b", text_lower)
        or re.search(r"\b(?:0?[1-9]|[12]\d|3[01])[-/.](?:0?[1-9]|1[0-2])[-/.](?:20\d{2})\b", text_lower)
    )
    if not has_date:
        violations.append(
            AuditViolation(
                rule_id="EU-DATE-005",
                regulatory_clause="EU Reg 1169/2011 Art. 24",
                severity=Severity.WARNING,
                detected_issue="Missing 'Best before' or 'Use by' date marking.",
                snippet=None,
                remediation_recommendation="Add a 'Best before' or 'Use by' date in DD/MM/YYYY format.",
            )
        )

    # 6. Food Business Operator (FBO) Name & Address (Reg 1169/2011 Art. 8 & 9)
    has_fbo = any(
        kw in text_lower
        for kw in ("imported by", "distributed by", "manufactured by", "packed by", "gmbh", "b.v.", "s.a.", "s.r.l.", "ltd", "eu address")
    )
    if not has_fbo:
        violations.append(
            AuditViolation(
                rule_id="EU-FBO-006",
                regulatory_clause="EU Reg 1169/2011 Art. 9(1)(h)",
                severity=Severity.WARNING,
                detected_issue="EU Food Business Operator (FBO) name and address not detected.",
                snippet=None,
                remediation_recommendation=(
                    "Include the name and EU-established address of the responsible Food Business Operator or importer."
                ),
            )
        )

    return violations


def evaluate_agro_ghs(payload: LabelInspectionPayload) -> List[AuditViolation]:
    """
    Deterministic UN GHS Rev. 10 & B2B Fertilizer / Agri-Chemical Export Label Auditor
    (e.g., Urea, DAP, MOP, NPK bulk bags and chemical drums).
    """
    violations: List[AuditViolation] = []
    raw_text = payload.raw_text
    text_lower = raw_text.lower()

    # 1. Mandatory GHS Signal Word (UN GHS §1.4.10.5.2)
    has_signal = bool(
        re.search(r"\b(?:danger|warning)\b", text_lower)
        or re.search(r"(?:خطر|تحذير)", raw_text)
    )
    if not has_signal:
        violations.append(
            AuditViolation(
                rule_id="GHS-SIG-001",
                regulatory_clause="UN GHS Rev. 10 §1.4.10.5.2(a)",
                severity=Severity.CRITICAL,
                detected_issue="Missing GHS Signal Word ('DANGER' or 'WARNING').",
                snippet=None,
                remediation_recommendation=(
                    "Print the required GHS signal word ('DANGER' or 'WARNING', plus Arabic 'خطر'/'تحذير' for GCC) prominently."
                ),
            )
        )

    # 2. Hazard / Precautionary Statements (UN GHS §1.4.10.5.2(b)-(c))
    has_hazard_or_precaution = bool(
        re.search(r"\b[hp][2-4]\d{2}\b", text_lower)
        or any(
            phrase in text_lower
            for phrase in (
                "keep out of reach of children",
                "wear protective",
                "avoid contact",
                "causes eye",
                "causes skin",
                "store in a cool",
                "oxidizer",
                "harmful if swallowed",
                "precautionary",
                "hazard",
            )
        )
    )
    if not has_hazard_or_precaution:
        violations.append(
            AuditViolation(
                rule_id="GHS-HAZ-002",
                regulatory_clause="UN GHS Rev. 10 §1.4.10.5.2(b)-(c)",
                severity=Severity.CRITICAL,
                detected_issue="Missing GHS hazard/precautionary statements (H/P codes or handling warnings).",
                snippet=None,
                remediation_recommendation=(
                    "Add applicable GHS H-statements and P-statements (e.g., P102 Keep out of reach of children, "
                    "P280 Wear protective gloves/eye protection)."
                ),
            )
        )

    # 3. Chemical / Fertilizer Composition or CAS / NPK Identifier
    has_composition = bool(
        re.search(r"\b(?:npk|cas\s*no\.?|urea|dap|mop|nitrogen|phosphorus|potassium|active\s+ingredient|composition)\b", text_lower)
        or re.search(r"\b\d{1,2}\s*-\s*\d{1,2}\s*-\s*\d{1,2}\b", text_lower)
        or re.search(r"\b\d+(?:\.\d+)?\s*%", text_lower)
    )
    if not has_composition:
        violations.append(
            AuditViolation(
                rule_id="GHS-CMP-003",
                regulatory_clause="UN GHS §1.4.10.5.2(d) / Fertilizer Trade Standards",
                severity=Severity.WARNING,
                detected_issue="Chemical identifier, CAS number, or NPK nutrient composition percentage not detected.",
                snippet=None,
                remediation_recommendation=(
                    "Declare exact chemical grade or nutrient analysis (e.g., 'Urea 46% N', 'DAP 18-46-0', or CAS number)."
                ),
            )
        )

    # 4. Bulk Net Weight in Metric Units
    has_weight = bool(
        re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|mt|metric\s+tons?|tons?|l|liters?|litres?|g)\b", text_lower)
    )
    if not has_weight:
        violations.append(
            AuditViolation(
                rule_id="GHS-NET-004",
                regulatory_clause="B2B Bulk Packaging Weight Standard",
                severity=Severity.WARNING,
                detected_issue="Net weight declaration (kg / MT / L) missing from agro-chemical packaging.",
                snippet=None,
                remediation_recommendation="Print net weight clearly (e.g., 'Net Weight: 50 kg' or '1,000 kg Jumbo Bag').",
            )
        )

    # 5. Batch / Lot Traceability
    has_batch = bool(re.search(r"\b(?:batch|lot|mfg|prod(?:uction)?\s+date)\b", text_lower))
    if not has_batch:
        violations.append(
            AuditViolation(
                rule_id="GHS-LOT-005",
                regulatory_clause="B2B Trade Traceability & COA Linkage",
                severity=Severity.WARNING,
                detected_issue="Batch or Lot number not detected for Certificate of Analysis (COA) traceability.",
                snippet=None,
                remediation_recommendation="Include a Batch/Lot number matching the shipment Certificate of Analysis (COA).",
            )
        )

    # 6. UAE Market Overlay: Arabic & Country of Origin required if jurisdiction is MOIAT_UAE
    if payload.jurisdiction == Jurisdiction.MOIAT_UAE:
        if not re.search(r"[\u0600-\u06FF]", raw_text):
            violations.append(
                AuditViolation(
                    rule_id="UAE-LANG-001",
                    regulatory_clause="UAE MoIAT / GCC Chemical & Consumer Labelling",
                    severity=Severity.CRITICAL,
                    detected_issue="UAE-bound agro-chemical label contains no Arabic text.",
                    snippet=None,
                    remediation_recommendation="Add Arabic product name, safety warnings, and origin for UAE/GCC customs clearance.",
                )
            )
        if not any(kw in text_lower for kw in ("made in", "product of", "country of origin", "origin:", "صنع في")):
            violations.append(
                AuditViolation(
                    rule_id="UAE-ORIGIN-003",
                    regulatory_clause="UAE Customs Country of Origin Requirement",
                    severity=Severity.WARNING,
                    detected_issue="Country of Origin not detected on UAE-bound shipment packaging.",
                    snippet=None,
                    remediation_recommendation="Declare explicit Country of Origin (e.g., 'Origin: Oman' / 'Made in UAE').",
                )
            )

    return violations
