import base64
from typing import Optional
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.auditor import (
    audit_invoice_text,
    extract_text_from_pdf,
    generate_invoice_from_notes,
    render_invoice_pdf_bytes,
)
from src.rate_card_db import list_all_pos

app = FastAPI(title="Automated Invoice Generator & Billing Auditor API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health_check():
    return {"status": "online", "service": "Invoice & Billing Auditor", "port": 8002}


@app.get("/api/purchase-orders")
def get_purchase_orders():
    return {"purchase_orders": list_all_pos()}


@app.post("/api/audit-invoice")
async def audit_vendor_invoice(
    api_key: str = Form(...),
    po_number: Optional[str] = Form(default=None),
    invoice_text: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
):
    try:
        raw_text = (invoice_text or "").strip()
        if file is not None:
            pdf_bytes = await file.read()
            raw_text = extract_text_from_pdf(pdf_bytes)

        if not raw_text:
            raise HTTPException(status_code=400, detail="Provide either an invoice PDF or pasted invoice text.")

        result = audit_invoice_text(
            raw_text=raw_text,
            api_key=api_key.strip(),
            override_po=po_number,
        )
        return result.model_dump()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


class GenerateInvoiceRequest(BaseModel):
    api_key: str
    work_notes: str
    tax_rate_percent: float = 0.0


@app.post("/api/generate-invoice")
def create_client_invoice(req: GenerateInvoiceRequest):
    try:
        invoice = generate_invoice_from_notes(
            work_notes=req.work_notes.strip(),
            tax_rate_percent=req.tax_rate_percent,
            api_key=req.api_key.strip(),
        )
        pdf_bytes = render_invoice_pdf_bytes(invoice)
        pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")

        return {
            "invoice": invoice.model_dump(),
            "pdf_base64": pdf_base64,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))