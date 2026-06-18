# XtraVal — Extract and Validate

**AI-Powered Health Data Quality System for Primary Healthcare Facilities**

XtraVal uses vision-capable Large Language Models (LLMs) to extract structured data from photographs of handwritten PHC facility registers and cross-validates them against multiple digital data sources. Built for Enugu State Primary Health Care Development Agency (ENPHCDA), Nigeria.

---

## Table of Contents

- [Overview](#overview)
- [The Problem](#the-problem)
- [How XtraVal Works](#how-xtraval-works)
- [System Architecture](#system-architecture)
- [Project Structure](#project-structure)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Database Setup](#database-setup)
- [Usage](#usage)
  - [1. Facility Crosswalk](#1-facility-crosswalk)
  - [2. Data Pull (ePHC + DHIS2)](#2-data-pull-ephc--dhis2)
  - [3. Image Collection (ODK Bridge)](#3-image-collection-odk-bridge)
  - [4. LLM Extraction](#4-llm-extraction)
  - [5. Human Verification](#5-human-verification)
- [API Endpoints](#api-endpoints)
- [Frontend Integration](#frontend-integration)
- [Data Sources](#data-sources)
- [Indicators](#indicators)
- [Models Reference](#models-reference)
- [Cost Estimates](#cost-estimates)
- [Research Context](#research-context)
- [License](#license)
- [Author](#author)

---

## Overview

Nigeria's 30,000+ PHC facilities record patient data in handwritten paper registers. Health workers manually tally these into Monthly Summary Forms (MSFs), which are then keyed into DHIS2. This register → MSF → DHIS2 pipeline introduces 20–40% error rates at each transition point.

XtraVal addresses this by:

1. **Extracting** structured data directly from register photographs using vision LLMs (Claude Sonnet, Llama 3.2 Vision)
2. **Validating** the extracted data against ePHC weekly reports and DHIS2 monthly submissions
3. **Detecting** discrepancies across six pairwise comparison points between four data sources

## The Problem

```
Register (handwritten) → MSF (manual tally) → DHIS2 (data entry)
      ↓ errors                ↓ errors              ↓ errors
   miscounting            transposition          selective reporting
   missed rows            arithmetic errors      data fabrication
```

Each arrow introduces errors. By the time data reaches DHIS2, it may bear little resemblance to what was originally recorded in the facility register.

## How XtraVal Works

```
┌─────────────┐     ┌──────────────┐     ┌──────────────┐     ┌───────────────┐
│  Supervisor  │     │   XtraVal    │     │   Human      │     │  Cross-Source  │
│  photographs │────▶│   LLM        │────▶│   Reviewer   │────▶│  Validation   │
│  register    │     │   extracts   │     │   verifies   │     │  & Anomaly    │
│  pages       │     │   JSON data  │     │   corrections│     │  Detection    │
└─────────────┘     └──────────────┘     └──────────────┘     └───────────────┘
       │                                                              │
       │            ┌──────────────┐     ┌──────────────┐             │
       │            │  ePHC Weekly │     │  DHIS2       │             │
       │            │  Reports     │────▶│  Monthly     │─────────────┘
       │            │  (digital)   │     │  Submissions │
       │            └──────────────┘     └──────────────┘
       │                                        ▲
       └────────────────────────────────────────┘
                    6 pairwise comparisons
```

## System Architecture

XtraVal is a Django REST Framework application with three apps:

| App | Purpose |
|-----|---------|
| `apps/capture` | Image ingestion, S3 storage, facility crosswalk |
| `apps/extraction` | LLM-based data extraction pipeline |
| `apps/validation` | Cross-source comparison and anomaly detection |

**Infrastructure:**
- **Backend:** Django 6.0 + Django REST Framework + PostgreSQL
- **Image Storage:** Amazon S3 (private bucket with presigned URLs)
- **Data Collection:** KoboToolbox (ODK XLSForm) → Bridge script → S3 → Django
- **LLM (Cloud):** Anthropic Claude Sonnet via API
- **LLM (Local):** Ollama + Llama 3.2 Vision (11B parameters)
- **Frontend:** React component embedded in the ePHC dashboard (separate repo)

**Key Design Decisions:**
- Shares PostgreSQL database with the ePHC system (cost optimization)
- SQLite for local development, PostgreSQL on AWS RDS for production
- JWT authentication shared with ePHC (same `SECRET_KEY`)
- Privacy-by-design: patient names are never extracted

---

## Project Structure

```
ml-phc-data-quality-engine/
├── apps/
│   ├── capture/                    # Image ingestion and storage
│   │   ├── models.py              # FacilityCrosswalk, RegisterImage, DataSourceLog
│   │   ├── admin.py
│   │   ├── serializers.py
│   │   ├── views.py
│   │   └── urls.py
│   ├── extraction/                 # LLM extraction pipeline
│   │   ├── models.py              # ExtractionJob, ExtractedRecord
│   │   ├── schemas.py             # Pydantic validation schemas (ANC, RI, Delivery, MSF)
│   │   ├── image_preprocessor.py  # OpenCV CLAHE, resize, auto-rotate
│   │   ├── prompt_templates.py    # Register-specific LLM prompts (NHMIS v2019)
│   │   ├── llm_client.py          # Anthropic Claude API wrapper
│   │   ├── local_model.py         # Ollama local model wrapper
│   │   ├── parser.py              # JSON extraction + Pydantic validation
│   │   ├── admin.py
│   │   ├── serializers.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   └── management/
│   │       └── commands/
│   │           └── extract_images.py   # Main extraction pipeline command
│   └── validation/                # Cross-source comparison (Lap 3)
│       └── models.py              # MonthlyFacilitySummary, AnomalyAlert
├── config/
│   ├── settings.py                # Django settings (SQLite local, PostgreSQL prod)
│   └── urls.py                    # URL routing
├── core/                          # Minimal User model mirror (shared auth with ePHC)
│   └── models.py
├── data/                          # CSV data files for crosswalk building
├── docs/                          # Paper drafts and documentation
├── notebooks/                     # Jupyter notebooks for analysis
│   └── 01_facility_crosswalk.ipynb
├── scripts/
│   ├── odk_bridge.py             # KoboToolbox → S3 → Django pipeline
│   ├── load_crosswalk.py         # Load facility crosswalk from CSV
│   └── test_s3.py                # S3 connectivity test
├── src/
│   └── connectors/
│       ├── dhis2_client.py       # DHIS2 REST API client
│       └── ephc_connector.py     # ePHC PostgreSQL direct query
├── manage.py
├── requirements.txt
├── setup.py
├── .env.example
└── README.md
```

---

## Requirements

### System Requirements

- Python 3.12+
- PostgreSQL 14+ (production) or SQLite (local development)
- Node.js 18+ (only if running the frontend locally)

### Python Dependencies

```
# Core framework
Django>=6.0
djangorestframework>=3.15
djangorestframework-simplejwt>=5.3
django-cors-headers>=4.3

# Data processing
pandas>=2.2
numpy>=1.26
pydantic>=2.0

# Image preprocessing
opencv-python>=4.8
Pillow>=10.0

# LLM clients
anthropic>=0.25                   # Claude API (cloud extraction)
requests>=2.31                    # Ollama API (local extraction)

# AWS services
boto3>=1.34                       # S3 image storage

# Database
psycopg2-binary>=2.9              # PostgreSQL adapter (production)

# Facility matching
fuzzywuzzy>=0.18
python-Levenshtein>=0.25

# Environment
python-dotenv>=1.0

# Optional: Jupyter notebooks
jupyter>=1.0
ipython>=8.0
```

### External Services

| Service | Purpose | Required? |
|---------|---------|-----------|
| Anthropic API | Cloud LLM extraction (Claude Sonnet) | Yes (for cloud mode) |
| Ollama | Local LLM extraction (Llama 3.2 Vision) | Yes (for local mode) |
| Amazon S3 | Register image storage | Yes |
| Amazon RDS | PostgreSQL database (production) | Production only |
| KoboToolbox | ODK data collection forms | Yes |
| DHIS2 | National health data system | Yes (for DHIS2 data pulls) |

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/zemadata/ml-phc-data-quality-engine.git
cd ml-phc-data-quality-engine
```

### 2. Create virtual environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

```bash
cp .env.example .env
# Edit .env with your credentials (see Configuration section below)
```

### 5. Run migrations

```bash
python manage.py migrate
```

### 6. Create superuser

```bash
python manage.py createsuperuser
```

### 7. Start the development server

```bash
python manage.py runserver 0.0.0.0:8001
```

XtraVal runs on port 8001 by default (port 8000 is reserved for the ePHC system).

---

## Configuration

Create a `.env` file in the project root with these variables:

```env
# Django
SECRET_KEY=your-django-secret-key
DEBUG=True

# Database (production — comment out for SQLite local dev)
# DB_NAME=ephc_db
# DB_USER=zemadata
# DB_PASSWORD=your-db-password
# DB_HOST=your-rds-endpoint.us-east-1.rds.amazonaws.com
# DB_PORT=5432

# AWS S3
AWS_ACCESS_KEY_ID=your-aws-access-key
AWS_SECRET_ACCESS_KEY=your-aws-secret-key
AWS_S3_BUCKET_NAME=xtraval
AWS_S3_REGION=us-east-1

# Anthropic (for cloud LLM extraction)
ANTHROPIC_API_KEY=sk-ant-your-api-key

# Ollama (for local LLM extraction)
OLLAMA_HOST=http://localhost:11434

# KoboToolbox
KOBO_API_URL=https://kf.kobotoolbox.org
KOBO_API_TOKEN=your-kobo-token
KOBO_FORM_UID=your-form-uid

# DHIS2
DHIS2_BASE_URL=https://dhis2nigeria.org.ng/dhis
DHIS2_USERNAME=your-dhis2-username
DHIS2_PASSWORD=your-dhis2-password

# ePHC Database (read-only access for data pulls)
EPHC_DB_NAME=ephc_db
EPHC_DB_USER=zemadata
EPHC_DB_PASSWORD=your-ephc-db-password
EPHC_DB_HOST=your-rds-endpoint.us-east-1.rds.amazonaws.com
EPHC_DB_PORT=5432
```

---

## Database Setup

### Local Development (SQLite)

No additional setup needed. Django uses `db.sqlite3` automatically.

### Production (PostgreSQL on AWS RDS)

XtraVal shares the ePHC PostgreSQL database. Its tables are auto-prefixed by Django's app naming convention:

```
capture_facilitycrosswalk
capture_registerimage
capture_datasourcelog
extraction_extractionjob
extraction_extractedrecord
validation_monthlyfacilitysummary
validation_anomalyalert
```

These tables coexist safely with ePHC tables (`core_user`, `core_phc`, `core_weeklyreport`, etc.).

### SQL Views (on production DB)

Two read-only views must be created on the shared PostgreSQL database:

```sql
-- Facility list with LGA names
CREATE OR REPLACE VIEW ml_facility_list AS
SELECT p.id AS ephc_id, p.name AS ephc_name, l.name AS lga_name
FROM core_phc p JOIN core_lga l ON p.lga_id = l.id;

-- Monthly aggregated ePHC data
CREATE OR REPLACE VIEW ml_monthly_summary AS
SELECT phc_id AS facility_id,
       DATE_TRUNC('month', report_date)::DATE AS month,
       SUM(bcg_count) AS bcg, SUM(penta3_count) AS penta3,
       SUM(anc1_count) AS anc1, SUM(anc4_count) AS anc4,
       SUM(deliveries) AS deliveries,
       COUNT(*) AS weeks_reported
FROM core_weeklyreport
GROUP BY phc_id, DATE_TRUNC('month', report_date);
```

---

## Usage

### 1. Facility Crosswalk

Build the mapping between ePHC facility IDs and DHIS2 organisation unit UIDs:

```bash
# Using the Jupyter notebook (interactive, with fuzzy matching):
jupyter notebook notebooks/01_facility_crosswalk.ipynb

# Or load from a pre-built CSV:
python scripts/load_crosswalk.py
```

### 2. Data Pull (ePHC + DHIS2)

Pull monthly data from both digital sources:

```bash
python manage.py pull_data --start 2026-01 --end 2026-03
```

This fetches DHIS2 analytics via API and ePHC data via SQL views, storing both in `MonthlyFacilitySummary`.

### 3. Image Collection (ODK Bridge)

After supervisors submit register photographs via KoboToolbox:

```bash
python scripts/odk_bridge.py
```

The bridge:
1. Fetches new submissions from KoboToolbox API
2. Downloads each image attachment
3. Renames with standardized convention (`{facility_id}_{type}_{month}_p{page}_{timestamp}.jpg`)
4. Uploads to S3
5. Creates `RegisterImage` records in Django

### 4. LLM Extraction

Process pending images through the extraction pipeline:

```bash
# Process all pending images with Claude (cloud):
python manage.py extract_images

# Process only ANC registers:
python manage.py extract_images --register-type anc

# Use local Ollama model instead:
python manage.py extract_images --backend local

# Limit to 5 images (for testing):
python manage.py extract_images --limit 5

# Dry run (preprocess only, no LLM call):
python manage.py extract_images --dry-run

# Reprocess previously failed/extracted images:
python manage.py extract_images --reprocess --limit 10

# Skip CLAHE enhancement:
python manage.py extract_images --no-clahe
```

### 5. Human Verification

The verification interface is a React component in the ePHC frontend dashboard. It provides:

- Side-by-side view: register photograph (zoomable, rotatable) + extracted data table
- Accept / Edit / Reject buttons per record
- Confidence color indicators (green/amber/red)
- "Approve all & save" for batch verification
- Navigation between extraction jobs

API endpoints for programmatic verification:

```bash
# List pending jobs:
curl http://localhost:8001/api/extraction/jobs/?pending_only=true

# Get job detail with all records:
curl http://localhost:8001/api/extraction/jobs/1/

# Verify a record:
curl -X PATCH http://localhost:8001/api/extraction/records/1/verify/ \
  -H "Content-Type: application/json" \
  -d '{"verification_status": "verified", "verified_by": "Uche Ezema"}'

# Correct a record:
curl -X PATCH http://localhost:8001/api/extraction/records/2/verify/ \
  -H "Content-Type: application/json" \
  -d '{"verification_status": "corrected", "verified_by": "Uche Ezema", "corrected_data": {"age": 28}}'
```

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/extraction/jobs/` | List extraction jobs (filterable) |
| `GET` | `/api/extraction/jobs/<id>/` | Job detail with all records |
| `GET` | `/api/extraction/records/` | List extracted records (filterable) |
| `PATCH` | `/api/extraction/records/<id>/verify/` | Verify/correct/reject a record |
| `GET` | `/api/extraction/stats/` | Pipeline summary statistics |

**Query parameters for `/jobs/`:**
- `?status=completed` — filter by job status
- `?pending_only=true` — only jobs with unreviewed records
- `?register_type=anc` — filter by register type

**Query parameters for `/records/`:**
- `?verification_status=pending` — filter by review status
- `?register_type=ri` — filter by register type
- `?low_confidence=true` — records with confidence < 0.7
- `?job_id=42` — records from a specific job

---

## Frontend Integration

The verification dashboard (`VerificationDashboard.tsx`) is a React component designed for the ePHC frontend. It connects to XtraVal's API on port 8001.

**Setup:**
1. Copy `VerificationDashboard.tsx` to `src/components/` in the ePHC React project
2. Add route in `App.tsx`:
   ```tsx
   import VerificationDashboard from '@components/VerificationDashboard';
   // ...
   <Route path="/verification_dashboard"
     element={<ProtectedRoute><Layout><VerificationDashboard /></Layout></ProtectedRoute>} />
   ```
3. Update `Sidebar.tsx` to add navigation link
4. Ensure XtraVal's `CORS_ALLOWED_ORIGINS` includes the frontend origin

---

## Data Sources

XtraVal integrates four data sources, enabling six pairwise comparisons:

| # | Source | Type | Collection Method |
|---|--------|------|-------------------|
| 1 | Facility Registers | Individual records | Photographed via KoboToolbox, LLM-extracted |
| 2 | Monthly Summary Forms (MSF) | Aggregated totals | Photographed via KoboToolbox, LLM-extracted |
| 3 | ePHC Weekly Reports | Aggregated weekly | SQL query from shared PostgreSQL |
| 4 | DHIS2 Monthly Submissions | Aggregated monthly | REST API pull |

**Six Pairwise Comparisons:**

| Pair | Comparison | Error Type Detected |
|------|-----------|-------------------|
| 1 | Register → MSF | Tallying errors |
| 2 | Register → ePHC | Digital entry errors |
| 3 | Register → DHIS2 | End-to-end pipeline errors |
| 4 | MSF → ePHC | Parallel reporting inconsistencies |
| 5 | MSF → DHIS2 | Transcription errors |
| 6 | ePHC → DHIS2 | System-level discrepancies |

---

## Indicators

XtraVal tracks five primary indicators and seven secondary indicators:

**Primary (Paper 1 focus):**
- BCG immunization doses
- Penta3 (third dose pentavalent vaccine)
- ANC1 (first antenatal care visit)
- ANC4 (fourth antenatal care visit)
- Facility deliveries

**Secondary (DQA checklist):**
- Skilled Birth Attendance (SBA)
- Infant Mortality Rate (IMR)
- Under-5 Mortality Rate (U5MR)
- Maternal Mortality Rate (MMR)
- Self Injectable DMPA-SC
- New Family Planning Acceptors
- Growth Monitoring Under 5
- Vitamin A Supplementation

---

## Models Reference

### Capture App

**FacilityCrosswalk** — Maps ePHC facility IDs to DHIS2 organisation unit UIDs. Built via fuzzy name matching.

**RegisterImage** — Metadata for each photographed register page: facility, register type, month, page number, S3 key, processing status (`pending` → `processing` → `extracted` → `verified`).

**DataSourceLog** — Audit trail of every data pull (DHIS2, ePHC, KoboToolbox).

### Extraction App

**ExtractionJob** — One per image processed. Tracks model used, processing time, token count, cost estimate, record counts, raw LLM response.

**ExtractedRecord** — One per patient row extracted. Stores: extracted data (JSON), validation status, confidence score, verification status (`pending` → `verified` / `corrected` / `rejected`), human corrections (separate field, never overwrites original).

### Validation App

**MonthlyFacilitySummary** — Harmonized monthly totals from all four data sources. One record per facility × month × source. Common schema across sources enables direct comparison.

**AnomalyAlert** — Flagged discrepancies from cross-source comparison (Lap 3).

---

## Cost Estimates

XtraVal is designed to be extremely low-cost:

| Item | Cost |
|------|------|
| Claude Sonnet API (100 pages) | ~$1.50–2.00 |
| S3 storage (1,000 images) | ~$0.10/month |
| AWS infrastructure | Shared with ePHC (no additional cost) |
| Ollama local inference | $0 (runs on existing hardware) |
| KoboToolbox | Free tier |
| All software dependencies | Open source |

**Total research evaluation cost: $2–5**

For production, local inference via Ollama (Llama 3.2 Vision on any NVIDIA GPU with 8GB+ VRAM) provides unlimited extraction at zero per-page cost.

---

## Research Context

XtraVal is the subject of two planned research papers:

**Paper 1:** LLM-assisted extraction and validation of PHC register data — comparing cloud LLMs (Claude Sonnet) vs. local SLMs (Llama 3.2 Vision) for handwritten register extraction accuracy.

**Paper 2:** ML-based anomaly detection across four concurrent health data sources — identifying systematic data quality patterns across the register → MSF → ePHC → DHIS2 pipeline.

**Target journals:** JAMIA, Journal of Biomedical Informatics, PLOS Digital Health

---

## Register Types Supported

XtraVal handles five Nigerian NHMIS Version 2019 register formats:

| Register                | NHMIS Code | Format | Pages |
|-------------------------|-----------|--------|-------|
| ANC (Antenatal Care)    | NHMIS/HF/ANC | Landscape, 2-page spread | Left: demographics, Right: clinical |
| Child Immunization (RI) | — | Portrait, single page | 3 rows per child (child + parents) |
| Labour & Delivery       | NHMIS/HF/LBR | Landscape, 2-page spread | Left: mother, Right: baby outcome |
| Monthly Summary Form    | — | Portrait, form layout | Aggregated monthly totals |
| Nutrition/Growth Monitoring | NHMIS/HF/NUTR_U5 | Landscape | Feeding + anthropometry |

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Author

**Godwin Uchenna Ezema**
Enugu State Primary Health Care Development Agency (ENPHCDA)
Enugu, Nigeria

Built in collaboration with @ezecc.
