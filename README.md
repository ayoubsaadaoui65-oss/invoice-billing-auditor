# Automated Invoice Generator & Billing Auditor

An AI-assisted accounts payable and client billing engine that separates **LLM structured extraction** from **deterministic Python arithmetic**—catching vendor rate overcharges, quantity cap violations, and unauthorized taxes before payout, or compiling raw work logs into downloadable PDF invoices.

## Architecture & Workflow

1. **Structured Extraction (`src/schemas.py` & `src/auditor.py`):**
   - Uses Gemini 3.5 Flash with strict Pydantic schemas (`ExtractedInvoice`, `GeneratedInvoice`) to parse unstructured PDFs, pasted bills, or work logs into typed line items.
2. **Purchase Order & Rate-Card Lookup (`src/rate_card_db.py`):**
   - Queries SQLite Purchase Orders (`purchase_orders` and `rate_card_items`) to retrieve locked unit prices, maximum approved quantities, and tax-exempt flags.
3. **Deterministic Math & PDF Engine (`src/auditor.py`):**
   - Performs 100% of line-item multiplication checks, rate-card comparisons, tax-exemption checks, and ReportLab PDF rendering in Python—eliminating AI math hallucinations.
4. **FastAPI Service (`api.py` on Port `8002`):**
   - `GET /api/purchase-orders` — Lists active Purchase Orders and contracted SKU rate cards.
   - `POST /api/audit-invoice` — Audits an uploaded invoice PDF or raw invoice text against a Purchase Order.
   - `POST /api/generate-invoice` — Converts raw work notes into a verified JSON invoice and base64-encoded PDF.

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn api:app --reload --port 8002