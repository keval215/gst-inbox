"""Is a locally extracted invoice trustworthy, or should a stronger reader look at it?"""

from app.money import to_paise
from app.services.extraction import ExtractedInvoice
from app.services.gstin import check_gstin

TOLERANCE_PAISE = 100  # one rupee, for rounding


def doubts(fields: ExtractedInvoice) -> list[str]:
    """Plain reasons the local result may be wrong."""
    reasons: list[str] = []

    missing = [label for label, value in [
        ("supplier GSTIN", fields.supplier_gstin),
        ("buyer GSTIN", fields.buyer_gstin),
        ("invoice number", fields.invoice_number),
        ("invoice date", fields.invoice_date),
        ("taxable value", fields.taxable_value),
        ("total", fields.total),
    ] if value in (None, "")]
    if missing:
        reasons.append("not read: " + ", ".join(missing))

    for label, gstin in [("supplier", fields.supplier_gstin), ("buyer", fields.buyer_gstin)]:
        if gstin and not check_gstin(gstin).ok:
            reasons.append(f"{label} GSTIN fails its checks")

    taxable = to_paise(fields.taxable_value)
    total = to_paise(fields.total)
    if taxable is not None and total is not None:
        parts = [to_paise(v) or 0 for v in (fields.cgst, fields.sgst, fields.igst, fields.cess, fields.round_off)]
        if abs(taxable + sum(parts) - total) > TOLERANCE_PAISE:
            reasons.append("taxable value plus taxes does not equal the total")

    cgst, sgst = to_paise(fields.cgst), to_paise(fields.sgst)
    if cgst and sgst and abs(cgst - sgst) > 1:
        reasons.append("CGST and SGST differ")

    if not fields.line_items:
        reasons.append("no line items read")
    elif taxable is not None:
        lines = [to_paise(line.taxable_value) for line in fields.line_items]
        if None in lines or abs(sum(lines) - taxable) > TOLERANCE_PAISE:
            reasons.append("line items do not add up to the taxable value")

    return reasons
