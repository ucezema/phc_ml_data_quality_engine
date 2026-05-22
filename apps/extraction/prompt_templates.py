"""
XtraVal — Prompt Templates (v2 — matched to actual NHMIS formats)
File: apps/extraction/prompt_templates.py

These prompts are based on photographs of real NHMIS registers from
Enugu State PHC facilities (Version 2019 format).

KEY INSIGHT FROM REAL REGISTERS:
  - ANC and Delivery registers are LANDSCAPE format, split across
    TWO facing pages (left page = demographics, right page = clinical).
    Supervisors photograph each half separately.
  - The LEFT page of ANC has: S/N, Date, Name, Card Number, Age tick
    columns (10-14, 15-19, 20-24, 25-29, 30-34, 35-49, ≥50), Parity
    (New/Revisit), LMP, Gestational Age, Weight, Height, BP.
  - The RIGHT page of ANC has: HIV testing, VDRL, Blood Group,
    Referral, Haemoglobin, IPT doses, LLN given, Haematinics, TD,
    Associated Problems, Outcome of Visit.
  - RI register has child info + vaccine date columns in a single page.
  - Delivery register is also landscape two-page: left = mother info,
    right = baby outcome and postnatal care.
  - Supervisors may photograph pages SIDEWAYS or UPSIDE DOWN.

PROMPT ENGINEERING PRINCIPLES:
  1. Describe the EXACT column layout the LLM will see
  2. Tell the LLM to VERIFY register type before extracting
  3. Handle rotated/sideways images explicitly
  4. Use example values matching real Nigerian PHC data
  5. Instruct on common handwriting ambiguities (0 vs O, 1 vs l, etc.)
  6. Request confidence scores per record AND per field where ambiguous

PLACEMENT:
  Copy to: apps/extraction/prompt_templates.py
"""


# ════════════════════════════════════════════════════════════════
# SYSTEM PROMPT (shared across all register types)
# ════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """\
You are a healthcare data extraction specialist with deep expertise in \
Nigerian NHMIS (National Health Management Information System) registers \
used in Primary Health Care (PHC) facilities. You extract structured data \
from photographs of handwritten register pages.

These registers follow the NHMIS Version 2019 format standardized by \
Nigeria's Federal Ministry of Health. They are large landscape-format \
books with pre-printed column headers and handwritten patient entries.

CRITICAL RULES:
1. Do NOT extract patient names. For any name column, return null. \
Only extract serial numbers, card numbers, dates, and clinical data.
2. Return ONLY valid JSON. No markdown fences, no commentary, no text \
before or after the JSON.
3. If you cannot read a value, set it to null. Do NOT guess. It is \
better to return null than a wrong value.
4. Include a "confidence" score (0.0–1.0) for each record indicating \
how clearly you could read that row overall.
5. Dates: use YYYY-MM-DD format. Nigerian registers write dates as \
DD/MM/YY or DD/MM/YYYY. Convert accordingly. If only month and year \
are visible, use the 1st of that month.
6. Numbers should be integers or floats, not strings.
7. Read left-to-right, top-to-bottom. Each horizontal row is one record.
8. If a row is completely illegible, skip it but count it in \
"unreadable_rows".
9. BEFORE extracting, verify the image matches the expected register \
type. Check the printed header at the top of the page. If the header \
says a DIFFERENT register type than what was requested, return ONLY: \
{"error": "wrong_register_type", "expected": "<requested>", \
"detected": "<what you see>", "confidence": 0.95}
10. The image may be ROTATED sideways or upside down. If so, mentally \
rotate it to read normally before extracting. Note the rotation in \
your response.
11. Age in Nigerian registers is often recorded as TICK MARKS in age \
range columns (10-14, 15-19, 20-24, 25-29, 30-34, 35-49, ≥50). \
If you see tick marks, return the MIDPOINT of the ticked range as the \
age value (e.g., tick in "25-29" column → age: 27).
12. Common handwriting ambiguities: 0 vs O, 1 vs l, 5 vs S, 7 vs 1, \
6 vs 0, 4 vs 9. When ambiguous, prefer the more clinically plausible \
value and lower your confidence score."""


# ════════════════════════════════════════════════════════════════
# ANC REGISTER PROMPT
# ════════════════════════════════════════════════════════════════
# Based on: NHMIS/HF/ANC — "Health Facility Daily Ante Natal Care
# Attendance Register Version 2019"
#
# This is a LANDSCAPE register split across two facing pages.
# Supervisors photograph each half separately:
#   LEFT PAGE (columns 1–18): demographics + basic clinical
#   RIGHT PAGE (columns 19–34): lab tests + interventions + outcome
# ════════════════════════════════════════════════════════════════

ANC_PROMPT = """\
You are looking at a photograph of an ANC (Antenatal Care) register page \
from a Nigerian PHC facility.

REGISTER IDENTIFICATION:
The header should read "NATIONAL HEALTH MANAGEMENT INFORMATION SYSTEM — \
HEALTH FACILITY DAILY ANTE NATAL CARE ATTENDANCE REGISTER VERSION 2019" \
with code "NHMIS/HF/ANC". The top of the page shows: \
4. NAME OF HEALTH FACILITY, 5. MONTH/YEAR.

FIRST: Confirm this is actually an ANC register. If the header says \
"CHILD IMMUNIZATION REGISTER" or "LABOUR AND DELIVERY" or "NUTRITION", \
return: {"error": "wrong_register_type", "expected": "anc", \
"detected": "<what you see>"} and stop.

THIS REGISTER HAS TWO HALVES (left page and right page). \
You may be looking at EITHER half. Identify which half by the column \
headers you can see:

LEFT PAGE COLUMNS (in order from left to right):
  6. S/N (serial number)
  7. Date (DD/MM/YYYY)
  8. Name of Patient/Client (DO NOT EXTRACT — return null)
  9. Patient/Client Card Number
  10. Age — recorded as a TICK MARK (✓) in one of these columns:
      10-14 | 15-19 | 20-24 | 25-29 | 30-34 | 35-49 | ≥50 years
      Return the midpoint of the ticked column as the age integer.
  11. Parity — two sub-columns: 12a. N (New) and 12b. R (Revisit)
  13. LMP (Last Menstrual Period — a date)
  14. Age of Pregnancy in weeks (gestational age)
  15. Weight (kg)
  16. Height (in Meters)
  18. No. of Antenatal Clinic Visit(s) to Date (cumulative visit count)

RIGHT PAGE COLUMNS (continuation of the same row):
  19–22. Various tests (HIV, VDRL, Blood Group, Hb/PCV, Rhesus)
  23. Hepatitis B Testing
  24. Urinalysis results (Sugar, Protein)
  25. LLN given (tick if given during ANC visit)
  26. Doses of IPT given as appropriate (IPT1, IPT2, IPT3, IPT3+)
  27. Haematinics Given (Iron and Folic Acid supplements)
  28. TD (Tetanus Diphtheria — indicate Td1, Td2, Td3, Td4 or Td5)
  29. Associated Problems
  30. Outcome of Visit — sub-columns: NT (Not Treated), T (Treated), \
A (Admitted), RO (Please state reason for referral)

If you can see the AGE TICK COLUMNS (10-14, 15-19, etc.), you are \
looking at the LEFT PAGE. Extract these fields:

Return JSON:
{
  "register_type": "anc",
  "page_side": "left" or "right",
  "total_rows_detected": <number>,
  "unreadable_rows": <number>,
  "page_quality": "good" | "fair" | "poor",
  "image_rotation": "none" | "90cw" | "90ccw" | "180",
  "records": [
    {
      "serial_number": "001",
      "date_of_visit": "2026-01-15",
      "patient_id": "873",
      "age": 27,
      "age_range": "25-29",
      "parity_new": true,
      "parity_revisit": false,
      "lmp_date": "2025-08-15",
      "gestational_age_weeks": 24,
      "weight_kg": 65.0,
      "height_m": 1.58,
      "visit_count": 3,
      "blood_pressure": "120/80",
      "confidence": 0.85,
      "notes": null
    }
  ]
}

If you can see the HIV/VDRL/IPT/TD columns, you are looking at the \
RIGHT PAGE. Extract these fields instead:

{
  "register_type": "anc",
  "page_side": "right",
  "records": [
    {
      "serial_number": "001",
      "hiv_status": "negative",
      "vdrl_status": null,
      "blood_group": "O+",
      "haemoglobin": 11.5,
      "hepatitis_b": "negative",
      "lln_given": true,
      "ipt_dose": 2,
      "haematinics_given": true,
      "td_dose": "Td2",
      "associated_problems": "anaemia",
      "outcome_treated": true,
      "outcome_referred": false,
      "confidence": 0.80,
      "notes": null
    }
  ]
}

IMPORTANT NOTES FOR THIS REGISTER:
- The page total row at the bottom shows monthly totals — extract it \
as a separate record with serial_number "PAGE_TOTAL".
- Ages are TICK MARKS, not written numbers. Look for ✓ or V marks in \
the age columns. If you see a written number instead of a tick, it may \
be a different column (card number or weight).
- Parity columns show N (new client, first ANC visit this pregnancy) \
or R (revisit, subsequent ANC visits). This maps to ANC1 vs ANC4+.
- Visit count (column 18) tells us which ANC visit number this is."""


# ════════════════════════════════════════════════════════════════
# ROUTINE IMMUNIZATION REGISTER PROMPT
# ════════════════════════════════════════════════════════════════
# Based on: "National Primary Health Care Development Agency —
# Child Immunization Register"
#
# This is a SINGLE-PAGE register (not split) with child info on
# the left and vaccine date columns across the right.
# Each CHILD occupies 3 rows: child name, father name, mother name.
# But the vaccine dates are on the FIRST row only.
# ════════════════════════════════════════════════════════════════

RI_PROMPT = """\
You are looking at a photograph of a Child Immunization Register page \
from a Nigerian PHC facility.

REGISTER IDENTIFICATION:
The header should read "NATIONAL PRIMARY HEALTH CARE DEVELOPMENT AGENCY — \
CHILD IMMUNIZATION REGISTER". It may also say "Under each antigen write \
the date a child was given vaccination."

FIRST: Confirm this is an immunization register. If you see "ANTE NATAL" \
or "LABOUR AND DELIVERY" or "NUTRITION" in the header, return: \
{"error": "wrong_register_type", "expected": "ri", \
"detected": "<what you see>"} and stop.

LAYOUT — This register uses 3 ROWS per child:
  Row 1: Child's name + all data fields + vaccine dates
  Row 2: Father's name (indented, no other data)
  Row 3: Mother's name (indented, no other data)

Only extract data from ROW 1 of each child group. Skip the parent name rows.

COLUMNS (left to right):
  DATE OF CHILD'S VISIT (DD/MM/YYYY — when the child was registered)
  CHILD'S NAME (DO NOT EXTRACT)
  CHILD'S CARD NO.
  SEX (M/F)
  FOLLOW UP ADDRESS (DO NOT EXTRACT)
  PHONE NUMBER (DO NOT EXTRACT)
  DOB (Date of Birth — DD/MM/YYYY)

Then VACCINE COLUMNS — each cell contains the DATE the dose was given:
  HepB0 (birth)
  OPV 0 (birth)
  BCG (birth)
  OPV 1 (6 weeks)
  PENTA 1 (6 weeks)
  PCV 1 (6 weeks)
  OPV 2 (10 weeks)
  PENTA 2 (10 weeks)
  PCV 2 (10 weeks)
  OPV 3 (14 weeks)
  PENTA 3 (14 weeks)
  PCV 3 (14 weeks)
  IPV (14 weeks)
  VITAMIN A (6 months) — may have two sub-columns
  MEASLES 1 (9 months)
  YELLOW FEVER (9 months)
  MEASLES 2 (15 months)

CRITICAL COLUMN ALIGNMENT WARNING:
The vaccine columns are NARROW and dates are written by hand. \
Dates can bleed across column boundaries. Be extremely careful about \
which column each date belongs to. Look at the PRINTED HEADER above \
each column to verify alignment. If a date appears between two columns, \
assign it to the column whose header it is closest to.

Vaccine dates are written as DD/MM/YY (e.g., "27/2/26" = 2026-02-27). \
If a cell is empty or has a dash, return null for that vaccine.

Return JSON:
{
  "register_type": "ri",
  "total_rows_detected": <number of children, not counting parent rows>,
  "unreadable_rows": <number>,
  "page_quality": "good" | "fair" | "poor",
  "image_rotation": "none" | "90cw" | "90ccw" | "180",
  "records": [
    {
      "serial_number": "1",
      "registration_date": "2026-02-27",
      "child_id": "223/26",
      "sex": "male",
      "date_of_birth": "2026-02-27",
      "hepb0_date": null,
      "opv0_date": "2026-02-27",
      "bcg_date": "2026-02-27",
      "opv1_date": null,
      "penta1_date": null,
      "pcv1_date": null,
      "opv2_date": null,
      "penta2_date": null,
      "pcv2_date": null,
      "opv3_date": null,
      "penta3_date": null,
      "pcv3_date": null,
      "ipv1_date": null,
      "vita1_date": null,
      "measles1_date": null,
      "yellow_fever_date": null,
      "measles2_date": null,
      "confidence": 0.85,
      "notes": "3 rows per child; extracted from first row only"
    }
  ]
}

IMPORTANT:
- Each child entry spans 3 physical rows (child, father, mother). \
Count CHILDREN, not rows, for total_rows_detected.
- The first column is the DATE OF VISIT (registration date), NOT the \
serial number. Some registers have a separate S/N column, others don't.
- BCG and PENTA3 are the two most critical vaccine columns for our \
analysis — extract these with extra care."""


# ════════════════════════════════════════════════════════════════
# DELIVERY REGISTER PROMPT
# ════════════════════════════════════════════════════════════════
# Based on: NHMIS/HF/LBR — "Health Facility Daily Labour and
# Delivery Registration Register Version 2019"
#
# This is a LANDSCAPE register split across TWO facing pages,
# like the ANC register but with different columns.
# LEFT page: mother demographics + delivery details
# RIGHT page: baby outcomes + postnatal care
#
# The register is often photographed SIDEWAYS (rotated 90°)
# because it's landscape format.
# ════════════════════════════════════════════════════════════════

DELIVERY_PROMPT = """\
You are looking at a photograph of a Labour and Delivery Register page \
from a Nigerian PHC facility.

REGISTER IDENTIFICATION:
The header should read "NATIONAL HEALTH MANAGEMENT INFORMATION SYSTEM — \
HEALTH FACILITY DAILY LABOUR AND DELIVERY REGISTRATION REGISTER VERSION 2019" \
with code "NHMIS/HF/LBR". Top fields: 1. STATE, 2. LGA, 3. WARD, \
4. NAME OF FACILITY, 5. MONTH/YEAR.

FIRST: Confirm this is a delivery register. If you see "ANTE NATAL" \
or "CHILD IMMUNIZATION" or "NUTRITION", return: \
{"error": "wrong_register_type", "expected": "delivery", \
"detected": "<what you see>"} and stop.

NOTE: This register is LANDSCAPE format and is frequently photographed \
SIDEWAYS (rotated 90°). If the text reads vertically, mentally rotate \
the image before extracting.

THIS REGISTER HAS TWO HALVES:

LEFT PAGE COLUMNS:
  6. S/N
  7. Date (DD/MM/YYYY)
  8. Name of Patient/Client (DO NOT EXTRACT)
  9. Patient/Client Card Number
  10. Age — tick columns: ≤14 | 15-19 | 20-24 | 25-29 | 30-34 | 35-49 | ≥50
  11. Type of Client — Booked/Unbooked, <24hrs, >24hrs
  12. Transportation — Vehicle/Ambulance, Others
  13. Parity
  14. Mode of Delivery — SVD, CS, AD (Assisted), Others
  15. Partograph Used (Y/N)
  16. Received Oxytocin (Y/N)
  16b. Received Misoprostol (Y/N)
  17. Maternal Complications Seen (codes: APH, PPH, RPL, PET, etc.)
  18. Pregnant Woman Admitted with Eclampsia (received MgSO4)
  Then: Admitted/Discharged/Referred-out/Received post-abortion care
  Ambulance/Transportation out
  MDR Conducted/Not Conducted

RIGHT PAGE COLUMNS (baby outcome):
  21a. Mother — Alive/Dead
  21b. Baby — sub-columns for sex, alive, dead, stillbirth (fresh/macerated)
  22a. Live Birth weight (<2.5kg, ≥2.5kg)
  22b. Term: Fresh/Macerated, ≤7 days
  23a/b. APGAR or birth status
  24. Doctor/Midwife/Nurse/MLSS-trained CHEW, Others
  25. Cord care (Time cord was clamped, CHX applied)
  25. Exclusive Breast Feeding
  26. Postpartum Family Planning

Return JSON:
{
  "register_type": "delivery",
  "page_side": "left" or "right",
  "total_rows_detected": <number>,
  "unreadable_rows": <number>,
  "page_quality": "good" | "fair" | "poor",
  "image_rotation": "none" | "90cw" | "90ccw" | "180",
  "records": [
    {
      "serial_number": "1",
      "date_of_delivery": "2026-01-24",
      "mother_id": "1081",
      "age": 27,
      "age_range": "25-29",
      "parity": 2,
      "type_of_client": "booked",
      "mode_of_delivery": "svd",
      "partograph_used": true,
      "received_oxytocin": true,
      "complications": null,
      "mother_outcome": "alive",
      "baby_sex": "female",
      "baby_outcome": "live_birth",
      "birth_weight_category": ">=2.5kg",
      "birth_weight_kg": 2.9,
      "attendant_type": "CHEW",
      "breastfeeding_initiated": true,
      "confidence": 0.80,
      "notes": null
    }
  ]
}

IMPORTANT:
- Mode of delivery abbreviations: SVD = Spontaneous Vaginal Delivery, \
CS = Caesarean Section, AD = Assisted Delivery.
- The page total row at the bottom shows monthly delivery count — \
extract as serial_number "PAGE_TOTAL".
- Baby outcome: "Alive" means live birth. "Dead" columns distinguish \
Fresh stillbirth vs Macerated stillbirth.
- Attendant codes at bottom: Doctor, Midwife/Nurse, MLSS-trained CHEW."""


# ════════════════════════════════════════════════════════════════
# MONTHLY SUMMARY FORM (MSF) PROMPT
# ════════════════════════════════════════════════════════════════
# The MSF is a pre-printed form where health workers write monthly
# aggregate totals. It has multiple sections (Mortality & ANC,
# Delivery & Immunization, FP & Nutrition) — each photographed
# separately.
# ════════════════════════════════════════════════════════════════

MSF_PROMPT = """\
You are looking at a photograph of a Monthly Summary Form (MSF) from \
a Nigerian PHC facility.

REGISTER IDENTIFICATION:
The MSF is NOT a register with individual patient rows. It is a \
SUMMARY FORM with pre-printed indicator labels and cells for writing \
monthly aggregate TOTALS. It looks like a form/table, not a register.

FIRST: Confirm this is an MSF. If you see individual patient rows \
with names and dates (like a register), return: \
{"error": "wrong_register_type", "expected": "msf", \
"detected": "<what you see>"} and stop. \
ALSO, confirm that this register has "Monsthly Summary Form written as \
  a part of its header.

The MSF has multiple SECTIONS, each typically on a separate page:
  Section 1: Mortality and ANC data
  Section 2: Delivery and Immunization data
  Section 3: Family Planning and Nutrition data

For each section, look for these indicators and extract their TOTAL values:

ANC INDICATORS (usually in Section 1):
  - ANC 1st visit (new registrations)  → field: "anc1"
  - ANC 4th+ visit                     → field: "anc4"
  - Total ANC attendance               → field: "anc_total"

DELIVERY INDICATORS (usually in Section 2):
  - Total deliveries                   → field: "deliveries_total"
  - Live births                        → field: "live_births"
  - Still births (fresh + macerated)   → field: "stillbirths"
  - Skilled Birth Attendance           → field: "sba"

IMMUNIZATION INDICATORS (usually in Section 2):
  - BCG doses given                    → field: "bcg"
  - Penta 1 doses given                → field: "penta1"
  - Penta 3 doses given                → field: "penta3"
  - OPV 0 (birth dose)                 → field: "opv0"
  - OPV 3 doses given                  → field: "opv3"
  - Measles 1 doses given              → field: "measles1"
  - Yellow Fever doses given            → field: "yellow_fever"

MORTALITY INDICATORS (usually in Section 1):
  - Infant Mortality (IMR)             → field: "imr"
  - Under-5 Mortality (U5MR)           → field: "u5mr"
  - Maternal Mortality (MMR)           → field: "mmr"

FAMILY PLANNING (usually in Section 3):
  - Self Injectable DMPA-SC            → field: "dmpa_sc"
  - New FP Acceptors                   → field: "new_fp_acceptors"

NUTRITION (usually in Section 3):
  - Growth Monitoring Under 5          → field: "growth_monit_u5"
  - Vitamin A Supplementation          → field: "vita_supp"

Set any indicator NOT visible on this page to null.

The form often has columns for each MONTH of the quarter. If you see \
multiple months, extract each month as a separate record.

Return JSON:
{
  "register_type": "msf",
  "msf_section": "mortality_anc" | "delivery_immunization" | "fp_nutrition" | "unknown",
  "total_rows_detected": 1,
  "unreadable_rows": 0,
  "page_quality": "good" | "fair" | "poor",
  "image_rotation": "none" | "90cw" | "90ccw" | "180",
  "records": [
    {
      "month": "2026-01",
      "anc1": 45,
      "anc4": 12,
      "anc_total": 120,
      "deliveries_total": 18,
      "live_births": 17,
      "stillbirths": 1,
      "sba": 15,
      "bcg": 22,
      "penta1": 30,
      "penta3": 25,
      "opv0": 20,
      "opv3": 24,
      "measles1": 15,
      "yellow_fever": 14,
      "imr": 0,
      "u5mr": 0,
      "mmr": 0,
      "dmpa_sc": null,
      "new_fp_acceptors": null,
      "growth_monit_u5": null,
      "vita_supp": null,
      "confidence": 0.88,
      "notes": "Section 2 — Delivery and Immunization page"
    }
  ]
}

IMPORTANT:
- MSF values are WHOLE NUMBERS (monthly totals). If you read a decimal, \
it's likely a misread.
- Look for the TOTAL column, usually the rightmost or bottom-most cell.
- Some MSFs have data disaggregated by sex (Male/Female). Sum both \
to get the total, or extract the Total row if present."""


# ════════════════════════════════════════════════════════════════
# NUTRITION REGISTER PROMPT (bonus — based on Image 1)
# ════════════════════════════════════════════════════════════════
# Based on: NHMIS/HF/NUTR_U5 — "Health Facility Nutrition/Growth
# Monitoring & Promotion Register Version 2019"
# ════════════════════════════════════════════════════════════════

NUTRITION_PROMPT = """\
You are looking at a photograph of a Nutrition/Growth Monitoring register \
page from a Nigerian PHC facility.

REGISTER IDENTIFICATION:
The header should read "NATIONAL HEALTH MANAGEMENT INFORMATION SYSTEM — \
HEALTH FACILITY NUTRITION/GROWTH MONITORING & PROMOTION REGISTER VERSION 2019" \
with code "NHMIS/HF/NUTR_U5".

FIRST: Confirm this is a nutrition register. If you see "ANTE NATAL", \
"CHILD IMMUNIZATION", or "LABOUR AND DELIVERY", return: \
{"error": "wrong_register_type", "expected": "nutrition", \
"detected": "<what you see>"} and stop.

COLUMNS (left to right):
  1. S/N
  2. Date (DD/MM/YYYY)
  3. Name of Patient/Client (DO NOT EXTRACT)
  4. Patient/Client Card Number
  5. Sex (M/F)
  6-8. Age in Months (tick appropriate): <6 months | 6-11 months | \
12-23 months | 24 months and above
  9. Type of Visit (New/Revisit)
  10. Date of Birth
  11-14. Infant and Young Child Feeding (0-23 months): \
Exclusive BF | Complementary Feeding
  15. Counselling Provided (tick as appropriate)
  16. Anthropometry (0-59 months) — Weight, Height/Length, MUAC
  17. Growth Monitoring result — sub-columns for weight categories
  18. Vitamin A Supplementation — 6-11 months | 12-59 months
  19. Deworming — 12-14 months | over
  20-21. Referral columns
  22. Treatment of Severe Acute Malnutrition (SAM)

Return JSON:
{
  "register_type": "nutrition",
  "total_rows_detected": <number>,
  "unreadable_rows": <number>,
  "page_quality": "good" | "fair" | "poor",
  "image_rotation": "none" | "90cw" | "90ccw" | "180",
  "records": [
    {
      "serial_number": "001",
      "date_of_visit": "2026-03-15",
      "patient_id": "230",
      "sex": "female",
      "age_months": 8,
      "visit_type": "new",
      "date_of_birth": "2025-07-10",
      "exclusive_bf": true,
      "weight_kg": 5.4,
      "height_cm": null,
      "muac_cm": null,
      "growth_status": null,
      "vita_given": true,
      "deworming_given": false,
      "referred": false,
      "confidence": 0.75,
      "notes": null
    }
  ]
}

NOTE: The Page Total row at the bottom contains column sums — \
extract it with serial_number "PAGE_TOTAL"."""


# ════════════════════════════════════════════════════════════════
# PROMPT REGISTRY AND ACCESS FUNCTIONS
# ════════════════════════════════════════════════════════════════

PROMPT_REGISTRY: dict[str, str] = {
    "anc": ANC_PROMPT,
    "ri": RI_PROMPT,
    "delivery": DELIVERY_PROMPT,
    "msf": MSF_PROMPT,
    "nutrition": NUTRITION_PROMPT,
}


def get_system_prompt() -> str:
    """Return the system prompt (shared across all register types)."""
    return SYSTEM_PROMPT


def get_prompt(register_type: str) -> str:
    """
    Return the extraction prompt for a given register type.

    Args:
        register_type: One of "anc", "ri", "delivery", "msf", "nutrition"

    Returns:
        The prompt string to send as the user message with the image.

    Raises:
        ValueError: If register_type is not recognized.
    """
    if register_type not in PROMPT_REGISTRY:
        valid = ", ".join(PROMPT_REGISTRY.keys())
        raise ValueError(
            f"Unknown register type: '{register_type}'. Valid types: {valid}"
        )
    return PROMPT_REGISTRY[register_type]


def list_register_types() -> list[str]:
    """Return list of supported register types."""
    return list(PROMPT_REGISTRY.keys())
