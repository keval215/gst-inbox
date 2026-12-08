"""What on an invoice a person should look at before trusting it."""

import json
import re

from app.models import Invoice

LOW_CONFIDENCE = 0.85

LABELS = {
    "supplier_name": "supplier",
    "supplier_gstin": "supplier GSTIN",
    "buyer_gstin": "buyer GSTIN",
    "invoice_number": "invoice number",
    "invoice_date": "date",
    "place_of_supply": "place of supply",
    "taxable_value": "taxable value",
    "cgst": "CGST",
    "sgst": "SGST",
    "igst": "IGST",
    "round_off": "round off",
    "total": "total",
    "line_items": "line items",
}

_REQUIRED = {
    "supplier_gstin": lambda i: i.supplier_gstin,
    "invoice_number": lambda i: i.invoice_number,
    "invoice_date": lambda i: i.invoice_date,
    "taxable_value": lambda i: i.taxable_paise,
    "total": lambda i: i.total_paise,
}


def supplier_name_read(name: str | None) -> bool:
    """OCR noise such as "|" or ")" is not a name."""
    return bool(name) and len(re.findall(r"[A-Za-z]", name)) >= 2


def confidence_map(invoice: Invoice) -> dict[str, float]:
    if not invoice.field_confidence:
        return {}
    try:
        return {k: float(v) for k, v in json.loads(invoice.field_confidence).items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def low_confidence_fields(invoice: Invoice) -> dict[str, float]:
    """Fields that have a value but a confidence below LOW_CONFIDENCE."""
    values = {
        "supplier_name": invoice.supplier_name, "supplier_gstin": invoice.supplier_gstin,
        "buyer_gstin": invoice.buyer_gstin, "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date, "place_of_supply": invoice.place_of_supply,
        "taxable_value": invoice.taxable_paise, "cgst": invoice.cgst_paise, "sgst": invoice.sgst_paise,
        "igst": invoice.igst_paise, "round_off": invoice.round_off_paise, "total": invoice.total_paise,
        "line_items": invoice.line_items or None,
    }
    return {f: c for f, c in confidence_map(invoice).items()
            if c < LOW_CONFIDENCE and values.get(f) not in (None, "", [])}


def attention(invoice: Invoice) -> dict[str, list[str]]:
    """{"not_read": [...labels], "unsure": [...labels]} for the inbox row and the invoice page."""
    not_read = [] if supplier_name_read(invoice.supplier_name) else ["supplier"]
    not_read += [LABELS[f] for f, get in _REQUIRED.items() if not get(invoice)]
    unsure = [LABELS.get(f, f) for f in low_confidence_fields(invoice)]
    return {"not_read": not_read, "unsure": unsure}


def gst_total(invoice: Invoice) -> int | None:
    """Sum of the GST components that were read; None when none of them was read."""
    parts = [invoice.cgst_paise, invoice.sgst_paise, invoice.igst_paise, invoice.cess_paise]
    read = [p for p in parts if p is not None]
    return sum(read) if read else None
