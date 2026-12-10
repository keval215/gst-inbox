"""Reviewer actions on an invoice: edit fields, approve, reject, reopen. Every change is written to the audit log."""

import json
import re
from datetime import date
from typing import Mapping

from sqlalchemy.orm import Session

from app.attention import confidence_map
from app.models import AuditLog, Invoice, InvoiceStatus, LineItem, Severity
from app.money import format_inr, to_paise
from app.services.ingest import get_or_create_fy
from app.services.validation import failed_results, run_validation

EDITABLE_STATUSES = (InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.READY)

TEXT_FIELDS = ("supplier_name", "buyer_name", "invoice_number")
GSTIN_FIELDS = ("supplier_gstin", "buyer_gstin")
MONEY_FIELDS = {  # form name -> invoice column
    "taxable_value": "taxable_paise", "cgst": "cgst_paise", "sgst": "sgst_paise", "igst": "igst_paise",
    "cess": "cess_paise", "round_off": "round_off_paise", "total": "total_paise",
}
COLUMN_TO_FIELD = {column: name for name, column in MONEY_FIELDS.items()}

RULE_HELP = {
    "REQUIRED_FIELDS": "A purchase invoice cannot be booked without these. Read them off the original and type them in.",
    "SUPPLIER_GSTIN": "Input tax credit is allowed only against a valid supplier GSTIN. A wrong digit is usually an OCR slip: compare with the original.",
    "BUYER_GSTIN": "The buyer GSTIN decides who can claim the credit. Check each character against the original.",
    "PAN_TYPE": "The 4th character of a GSTIN's PAN says what kind of holder it is (C company, P person, F firm ...). An impossible letter means the GSTIN is mistyped.",
    "BUYER_IS_CLIENT": "Credit can be claimed only on invoices addressed to the client's own GSTIN. If the invoice is for another entity, reject it.",
    "PLACE_OF_SUPPLY": "Place of supply decides CGST+SGST versus IGST, so it must be a real two-digit GST state code.",
    "POS_MATCHES_BUYER": "For goods the place of supply is normally the buyer's state. A mismatch can be genuine (ship-to differs), so confirm it is intended.",
    "SUPPLY_TYPE": "Supplier and place of supply in the same state means CGST+SGST; different states means IGST. The wrong tax head cannot be claimed correctly.",
    "CGST_EQ_SGST": "CGST and SGST are each charged at half the rate, so they must be equal.",
    "REVERSE_CHARGE": "Under reverse charge the buyer pays the tax, so the supplier should not have collected tax on the invoice.",
    "COMPOSITION": "A composition dealer cannot charge GST, and the buyer gets no credit on a bill of supply. Reject it or book it without credit.",
    "GST_RATES": "Only the slabs in force on the invoice date are valid. 12% and 28% were withdrawn on 22 September 2025.",
    "TAX_AMOUNT": "Tax should equal the taxable value times the rate. A difference usually means a misread amount or a wrong rate.",
    "LINE_AMOUNT": "Each line should equal quantity times price. A difference usually means a misread digit in that row.",
    "LINES_SUM": "The line items should add up to the taxable value in the totals box.",
    "TOTAL": "Taxable value plus all taxes plus round off should equal the grand total.",
    "ROUND_OFF": "Round off is a few rupees at most. A larger figure is probably a misread amount.",
    "CESS": "Cess applies only to a few goods. Check the item is covered and the amount belongs on the cess line.",
    "INVOICE_NUMBER": "A GST invoice number is at most 16 characters of letters, digits, / and -. Check for a misread symbol.",
    "HSN_SAC": "HSN codes have 4, 6 or 8 digits and SAC codes 6 digits. Fix the code from the original.",
    "INVOICE_DATE": "A future date, or a date before GST began, cannot be right.",
    "ITC_DEADLINE": "Credit on an invoice must be claimed by 30 November after the financial year ends (Section 16(4)). Check with the client before booking.",
    "DUPLICATE": "The same supplier and invoice number already exists in this financial year. Reject this one if it is the same bill.",
    "LOOKALIKE": "Another invoice has the same date and total. It may be the same bill under a different number, so compare them.",
    "READER_UNSURE": "The reader was not sure about these values. Compare them with the original before approving.",
}


RULE_NAMES = {
    "REQUIRED_FIELDS": "Required fields", "SUPPLIER_GSTIN": "Supplier GSTIN", "BUYER_GSTIN": "Buyer GSTIN",
    "PAN_TYPE": "PAN holder type", "BUYER_IS_CLIENT": "Billed to the client", "PLACE_OF_SUPPLY": "Place of supply",
    "POS_MATCHES_BUYER": "Place matches buyer state", "SUPPLY_TYPE": "CGST+SGST or IGST",
    "CGST_EQ_SGST": "CGST equals SGST", "REVERSE_CHARGE": "Reverse charge", "COMPOSITION": "Composition supplier",
    "GST_RATES": "GST rate slabs", "TAX_AMOUNT": "Tax amount", "LINE_AMOUNT": "Line amounts",
    "LINES_SUM": "Lines add up", "TOTAL": "Grand total", "ROUND_OFF": "Round off", "CESS": "Cess",
    "INVOICE_NUMBER": "Invoice number", "HSN_SAC": "HSN/SAC code", "INVOICE_DATE": "Invoice date",
    "ITC_DEADLINE": "Credit deadline", "DUPLICATE": "Duplicate invoice", "LOOKALIKE": "Look-alike invoice",
    "READER_UNSURE": "Reader unsure",
}


class ReviewError(Exception):
    """A reviewer action that cannot be done; the message is shown to the user."""


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _paise(label: str, raw: str | None, errors: list[str]) -> int | None:
    try:
        return to_paise(_clean(raw))
    except ValueError:
        errors.append(f"{label} is not an amount: {raw!r}.")
        return None


def _shown(column: str, value) -> str | None:
    if value is None:
        return None
    return format_inr(value) if column.endswith("_paise") else str(value)


def parse_lines(form: Mapping[str, str], errors: list[str]) -> list[dict]:
    """Line rows from the form; rows left completely empty are dropped."""
    lines = []
    try:
        count = int(form.get("line_count") or 0)
    except ValueError:
        count = 0
    for i in range(min(count, 200)):
        def get(key: str) -> str | None:
            return _clean(form.get(f"line_{i}_{key}"))

        description, hsn, qty, price, amount, rate = (get(k) for k in ("description", "hsn", "qty", "price", "amount", "rate"))
        if not any((description, hsn, qty, price, amount)):
            continue
        no = len(lines) + 1
        row = {"description": (description or "")[:300], "hsn_sac": re.sub(r"\s", "", hsn)[:8] if hsn else None,
               "quantity": None, "gst_rate_bp": None}
        try:
            row["quantity"] = float(qty.replace(",", "")) if qty else None
        except ValueError:
            errors.append(f"Line {no}: quantity {qty!r} is not a number.")
        try:
            row["gst_rate_bp"] = round(float(rate.replace("%", "")) * 100) if rate else None
        except ValueError:
            errors.append(f"Line {no}: GST rate {rate!r} is not a number.")
        row["unit_price_paise"] = _paise(f"Line {no} price", price, errors)
        row["taxable_paise"] = _paise(f"Line {no} amount", amount, errors)
        lines.append(row)
    return lines


def _line_summary(lines) -> str:
    def get(line, key):
        return line[key] if isinstance(line, dict) else getattr(line, key)

    keys = ("description", "hsn_sac", "quantity", "unit_price_paise", "taxable_paise", "gst_rate_bp")
    return json.dumps([[get(x, k) for k in keys] for x in lines], ensure_ascii=False)


def edit_invoice(session: Session, invoice: Invoice, form: Mapping[str, str], user_id: int | None = None) -> list[str]:
    """Apply the reviewer's changes, re-run the checks and return the names of the fields that changed."""
    if invoice.status not in EDITABLE_STATUSES:
        raise ReviewError("Reopen the invoice before editing it.")
    errors: list[str] = []
    changes: dict[str, object] = {}

    for name in TEXT_FIELDS:
        if name in form:
            changes[name] = _clean(form[name])
    for name in GSTIN_FIELDS:
        if name in form:
            value = _clean(form[name])
            changes[name] = re.sub(r"\s", "", value).upper() if value else None
    if "place_of_supply" in form:
        pos = _clean(form["place_of_supply"])
        if pos and not re.fullmatch(r"\d{2}", pos):
            errors.append("Place of supply must be a two-digit state code, for example 29.")
        else:
            changes["place_of_supply"] = pos
    if "invoice_date" in form:
        raw = _clean(form["invoice_date"])
        try:
            changes["invoice_date"] = date.fromisoformat(raw) if raw else None
        except ValueError:
            errors.append(f"Invoice date {raw!r} is not a date.")
    for name, column in MONEY_FIELDS.items():
        if name in form:
            changes[column] = _paise(name.replace("_", " ").capitalize(), form[name], errors)
    if "has_form" in form:
        changes["reverse_charge"] = form.get("reverse_charge") in ("on", "1", "true", "yes")

    lines = parse_lines(form, errors) if "line_count" in form else None
    if errors:
        raise ReviewError(" ".join(errors))

    audit, edited = [], []
    for column, new in changes.items():
        old = getattr(invoice, column)
        if old == new:
            continue
        audit.append(AuditLog(client_id=invoice.client_id, user_id=user_id, action="edit_field", entity_type="invoice",
                              entity_id=invoice.id, field=COLUMN_TO_FIELD.get(column, column),
                              old_value=_shown(column, old), new_value=_shown(column, new)))
        setattr(invoice, column, new)
        edited.append(COLUMN_TO_FIELD.get(column, column))

    if lines is not None and _line_summary(lines) != _line_summary(invoice.line_items):
        audit.append(AuditLog(client_id=invoice.client_id, user_id=user_id, action="edit_field", entity_type="invoice",
                              entity_id=invoice.id, field="line_items", old_value=_line_summary(invoice.line_items),
                              new_value=_line_summary(lines)))
        invoice.line_items.clear()
        session.flush()
        for n, row in enumerate(lines, start=1):
            invoice.line_items.append(LineItem(client_id=invoice.client_id, line_no=n, **row))
        edited.append("line_items")

    if not edited:
        return []
    if "invoice_date" in edited and invoice.invoice_date:
        invoice.financial_year_id = get_or_create_fy(session, invoice.client_id, invoice.invoice_date).id
    confidence = confidence_map(invoice)
    for name in edited:
        confidence.pop(name, None)  # a person has now read this field
    invoice.field_confidence = json.dumps(confidence) if confidence else None
    session.add_all(audit)
    session.flush()
    run_validation(session, invoice)
    session.commit()
    return edited


def approve(session: Session, invoice: Invoice, override: bool = False, user_id: int | None = None) -> None:
    if invoice.status not in EDITABLE_STATUSES:
        raise ReviewError(f"This invoice is already {invoice.status.replace('_', ' ')}.")
    errors = [r for r in failed_results(invoice) if r.severity == Severity.ERROR]
    if errors and not override:
        raise ReviewError(f"{len(errors)} check{'s are' if len(errors) != 1 else ' is'} still failing. "
                          "Fix them, or tick the box to approve anyway.")
    note = "approved" if not errors else "approved despite: " + ", ".join(r.rule_code for r in errors)
    invoice.status = InvoiceStatus.APPROVED
    session.add(AuditLog(client_id=invoice.client_id, user_id=user_id, action="approve", entity_type="invoice",
                         entity_id=invoice.id, new_value=note))
    session.commit()


def reject(session: Session, invoice: Invoice, reason: str | None, user_id: int | None = None) -> None:
    if invoice.status not in EDITABLE_STATUSES:
        raise ReviewError(f"This invoice is already {invoice.status.replace('_', ' ')}.")
    invoice.status = InvoiceStatus.REJECTED
    session.add(AuditLog(client_id=invoice.client_id, user_id=user_id, action="reject", entity_type="invoice",
                         entity_id=invoice.id, new_value=_clean(reason) or "rejected"))
    session.commit()


def reopen(session: Session, invoice: Invoice, user_id: int | None = None) -> None:
    if invoice.status not in (InvoiceStatus.APPROVED, InvoiceStatus.REJECTED):
        raise ReviewError("Only an approved or rejected invoice can be reopened.")
    session.add(AuditLog(client_id=invoice.client_id, user_id=user_id, action="reopen", entity_type="invoice",
                         entity_id=invoice.id, old_value=invoice.status))
    invoice.status = InvoiceStatus.NEEDS_REVIEW
    run_validation(session, invoice)
    session.commit()
