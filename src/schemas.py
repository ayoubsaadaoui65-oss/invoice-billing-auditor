from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    description: str = Field(..., description="Service or item description on the invoice")
    sku_code: Optional[str] = Field(default=None, description="SKU or service code if present")
    quantity: float = Field(..., description="Billed quantity or hours")
    unit_price: float = Field(..., description="Billed unit price or hourly rate in USD")
    billed_total: float = Field(..., description="Line total printed on the invoice")


class ExtractedInvoice(BaseModel):
    vendor_name: str
    invoice_number: str
    po_number: Optional[str] = Field(default=None, description="Referenced Purchase Order number")
    invoice_date: str
    subtotal: float
    tax_amount: float = 0.0
    total_amount: float
    line_items: List[ExtractedLineItem]


class AuditFinding(BaseModel):
    severity: Literal["PASS", "WARNING", "OVERCHARGE"]
    item_description: str
    expected_value: str
    billed_value: str
    variance_usd: float
    explanation: str


class InvoiceAuditResult(BaseModel):
    vendor_name: str
    invoice_number: str
    po_number: str
    status: Literal["APPROVED_FOR_PAYOUT", "DISCREPANCY_FLAGGED"]
    billed_total_usd: float
    verified_total_usd: float
    total_savings_usd: float
    findings: List[AuditFinding]


class GeneratedInvoiceItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    line_total: float


class GeneratedInvoice(BaseModel):
    invoice_number: str
    client_name: str
    client_email: str
    issue_date: str
    due_date: str
    payment_terms: str
    items: List[GeneratedInvoiceItem]
    subtotal_usd: float
    tax_usd: float
    grand_total_usd: float
    notes: str