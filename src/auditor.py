import io
from datetime import date, timedelta
from typing import Optional
from google import genai
from google.genai import types
from pypdf import PdfReader
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

from src.rate_card_db import get_po_details
from src.schemas import (
    AuditFinding,
    ExtractedInvoice,
    GeneratedInvoice,
    InvoiceAuditResult,
)

GEMINI_MODEL = "gemini-3.5-flash"


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n\n".join(pages).strip()


def audit_invoice_text(
    raw_text: str,
    api_key: str,
    override_po: Optional[str] = None,
) -> InvoiceAuditResult:
    client = genai.Client(api_key=api_key)

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=f"Extract every billing header and line item from this vendor invoice:\n\n{raw_text}",
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=ExtractedInvoice,
        ),
    )
    extracted: ExtractedInvoice = (
        response.parsed
        if response.parsed is not None
        else ExtractedInvoice.model_validate_json(response.text)
    )

    po_code = (override_po or extracted.po_number or "PO-2026-884").strip().upper()
    po_record = get_po_details(po_code)

    findings: list[AuditFinding] = []
    verified_subtotal = 0.0

    rate_map = {}
    if po_record:
        for rc in po_record["rate_card"]:
            rate_map[rc["sku_code"].upper()] = rc

    for item in extracted.line_items:
        # 1. Deterministic line arithmetic check
        expected_math = round(item.quantity * item.unit_price, 2)
        if abs(expected_math - item.billed_total) > 0.02:
            variance = round(item.billed_total - expected_math, 2)
            findings.append(
                AuditFinding(
                    severity="OVERCHARGE",
                    item_description=item.description,
                    expected_value=f"${expected_math:,.2f} ({item.quantity} × ${item.unit_price:,.2f})",
                    billed_value=f"${item.billed_total:,.2f}",
                    variance_usd=variance,
                    explanation="Line item multiplication error on vendor invoice.",
                )
            )

        # 2. Contracted rate card check
        matched_rc = rate_map.get((item.sku_code or "").upper())
        if not matched_rc and po_record:
            for rc in po_record["rate_card"]:
                if any(w in item.description.lower() for w in rc["service_name"].lower().split()[:2]):
                    matched_rc = rc
                    break

        if matched_rc:
            contracted_rate = matched_rc["contracted_rate_usd"]
            allowed_qty = min(item.quantity, matched_rc["max_approved_qty"])
            verified_line = round(allowed_qty * contracted_rate, 2)
            verified_subtotal += verified_line

            if item.unit_price > contracted_rate + 0.001:
                overcharge = round(item.billed_total - verified_line, 2)
                findings.append(
                    AuditFinding(
                        severity="OVERCHARGE",
                        item_description=f"{item.description} ({matched_rc['sku_code']})",
                        expected_value=f"${contracted_rate:,.2f} / unit (Contracted Rate)",
                        billed_value=f"${item.unit_price:,.2f} / unit",
                        variance_usd=overcharge,
                        explanation=f"Vendor billed above contracted rate in {po_code}.",
                    )
                )
            elif item.quantity > matched_rc["max_approved_qty"]:
                overcharge = round(item.billed_total - verified_line, 2)
                findings.append(
                    AuditFinding(
                        severity="WARNING",
                        item_description=f"{item.description} ({matched_rc['sku_code']})",
                        expected_value=f"Max {matched_rc['max_approved_qty']} units per {po_code}",
                        billed_value=f"{item.quantity} units billed",
                        variance_usd=overcharge,
                        explanation="Billed quantity exceeds Purchase Order cap.",
                    )
                )
            else:
                findings.append(
                    AuditFinding(
                        severity="PASS",
                        item_description=f"{item.description} ({matched_rc['sku_code']})",
                        expected_value=f"${verified_line:,.2f}",
                        billed_value=f"${item.billed_total:,.2f}",
                        variance_usd=0.0,
                        explanation=f"Matches {po_code} contracted rate and quantity cap.",
                    )
                )
        else:
            verified_subtotal += expected_math
            findings.append(
                AuditFinding(
                    severity="WARNING",
                    item_description=item.description,
                    expected_value="Listed on PO",
                    billed_value=f"${item.billed_total:,.2f}",
                    variance_usd=item.billed_total if po_record else 0.0,
                    explanation="Unrecognized line item not found on referenced Purchase Order.",
                )
            )

    # 3. Tax exemption check
    verified_tax = extracted.tax_amount
    if po_record and po_record["tax_exempt"] == 1 and extracted.tax_amount > 0:
        verified_tax = 0.0
        findings.append(
            AuditFinding(
                severity="OVERCHARGE",
                item_description="Sales Tax Charged on Tax-Exempt PO",
                expected_value="$0.00 (Tax-Exempt)",
                billed_value=f"${extracted.tax_amount:,.2f}",
                variance_usd=round(extracted.tax_amount, 2),
                explanation=f"{po_code} is marked tax-exempt; vendor erroneously added tax.",
            )
        )

    verified_total = round(verified_subtotal + verified_tax, 2)
    savings = round(max(0.0, extracted.total_amount - verified_total), 2)
    has_issues = any(f.severity in ("OVERCHARGE", "WARNING") for f in findings)

    return InvoiceAuditResult(
        vendor_name=extracted.vendor_name,
        invoice_number=extracted.invoice_number,
        po_number=po_code,
        status="DISCREPANCY_FLAGGED" if has_issues else "APPROVED_FOR_PAYOUT",
        billed_total_usd=round(extracted.total_amount, 2),
        verified_total_usd=verified_total,
        total_savings_usd=savings,
        findings=findings,
    )


def generate_invoice_from_notes(
    work_notes: str,
    tax_rate_percent: float,
    api_key: str,
) -> GeneratedInvoice:
    client = genai.Client(api_key=api_key)
    today_str = date.today().isoformat()
    due_str = (date.today() + timedelta(days=30)).isoformat()

    prompt = f"""Convert these raw work logs / scope notes into a clean, itemized client invoice.
Today's date: {today_str}. Default due date: {due_str} (Net 30 unless specified).
Tax rate: {tax_rate_percent}%.

Notes:
{work_notes}
"""
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=GeneratedInvoice,
        ),
    )
    inv: GeneratedInvoice = (
        response.parsed
        if response.parsed is not None
        else GeneratedInvoice.model_validate_json(response.text)
    )

    # Enforce exact deterministic math on generated totals
    subtotal = 0.0
    for item in inv.items:
        item.line_total = round(item.quantity * item.unit_price, 2)
        subtotal += item.line_total
    inv.subtotal_usd = round(subtotal, 2)
    inv.tax_usd = round(subtotal * (tax_rate_percent / 100.0), 2)
    inv.grand_total_usd = round(inv.subtotal_usd + inv.tax_usd, 2)
    return inv


def render_invoice_pdf_bytes(inv: GeneratedInvoice) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=LETTER)
    width, height = LETTER

    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, height - 60, f"INVOICE  #{inv.invoice_number}")

    c.setFont("Helvetica", 10)
    c.drawString(50, height - 85, f"Bill To: {inv.client_name} ({inv.client_email})")
    c.drawString(50, height - 100, f"Issue Date: {inv.issue_date}   |   Due Date: {inv.due_date}   |   Terms: {inv.payment_terms}")

    y = height - 145
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    c.drawString(330, y, "Qty")
    c.drawString(400, y, "Unit Price")
    c.drawString(490, y, "Total")
    c.line(50, y - 5, 560, y - 5)

    y -= 25
    c.setFont("Helvetica", 10)
    for item in inv.items:
        c.drawString(50, y, item.description[:48])
        c.drawString(330, y, f"{item.quantity:g}")
        c.drawString(400, y, f"${item.unit_price:,.2f}")
        c.drawString(490, y, f"${item.line_total:,.2f}")
        y -= 20

    y -= 15
    c.line(330, y + 10, 560, y + 10)
    c.drawString(400, y, "Subtotal:")
    c.drawString(490, y, f"${inv.subtotal_usd:,.2f}")
    y -= 18
    c.drawString(400, y, "Tax:")
    c.drawString(490, y, f"${inv.tax_usd:,.2f}")
    y -= 20
    c.setFont("Helvetica-Bold", 11)
    c.drawString(400, y, "Grand Total:")
    c.drawString(490, y, f"${inv.grand_total_usd:,.2f}")

    if inv.notes:
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(50, y - 40, f"Notes: {inv.notes[:95]}")

    c.showPage()
    c.save()
    return buffer.getvalue()