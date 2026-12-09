"""GST validation of one extracted invoice. Each rule returns a Finding, or None when its inputs were not read."""

import re
import sys
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attention import LABELS, confidence_map, low_confidence_fields, supplier_name_read
from app.models import AuditLog, Client, Invoice, InvoiceStatus, Severity, ValidationResult
from app.money import format_inr
from app.services.gstin import STATE_CODES, check_gstin

TOLERANCE = 100  # one rupee in paise, for rounding and unprinted round-off
SPLIT_TOLERANCE = 2  # CGST and SGST may differ by a paisa or two from rounding
GST_RATES_BP = {0, 10, 25, 100, 150, 300, 500, 1200, 1800, 2800, 4000}
WITHDRAWN_RATES_BP = {1200, 2800}  # slabs removed on 22 Sep 2025
GST_START = date(2017, 7, 1)
RATE_REFORM = date(2025, 9, 22)
TOBACCO_CESS_END = date(2026, 2, 1)
PAN_HOLDER_TYPES = "ABCFGHJLPT"  # 4th character of a PAN
COMPOSITION_TEXT = re.compile(r"composition\s+(taxable\s+person|dealer|scheme|levy)", re.I)
BILL_OF_SUPPLY_TEXT = re.compile(r"bill\s+of\s+supply", re.I)


@dataclass(frozen=True)
class Finding:
    code: str
    passed: bool
    severity: str
    field: str | None
    label: str  # short, shown in the inbox
    message: str  # full explanation


@dataclass
class Context:
    invoice: Invoice
    client: Client
    today: date
    duplicates: list[Invoice]  # earlier invoices with the same supplier GSTIN and number
    lookalikes: list[Invoice]  # earlier invoices with the same date and total from the same supplier or number
    text: str | None = None  # text read from the document, when it was read locally


def _ok(code: str, message: str, field: str | None = None) -> Finding:
    return Finding(code, True, Severity.ERROR, field, "", message)


def _fail(code: str, field: str | None, label: str, message: str, severity: str = Severity.ERROR) -> Finding:
    return Finding(code, False, severity, field, label, message)


def _inr(paise: int) -> str:
    return ("-" if paise < 0 else "") + "₹" + format_inr(abs(paise))


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _state(code: str) -> str:
    return f"{STATE_CODES[code]} ({code})" if code in STATE_CODES else code


def _pct(bp: int) -> str:
    return f"{bp / 100:g}%"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _state_of(gstin: str | None) -> str | None:
    code = (gstin or "")[:2]
    return code if code in STATE_CODES else None


def _place_of_supply(inv: Invoice) -> str | None:
    return (inv.place_of_supply or "").strip() or _state_of(inv.buyer_gstin)


def required_fields(c: Context) -> Finding:
    inv = c.invoice
    present = [
        ("supplier name", supplier_name_read(inv.supplier_name)),
        ("supplier GSTIN", bool(inv.supplier_gstin) or inv.reverse_charge),
        ("invoice number", bool(inv.invoice_number)),
        ("invoice date", inv.invoice_date is not None),
        ("taxable value", inv.taxable_paise is not None),
        ("total", inv.total_paise is not None),
    ]
    missing = [name for name, found in present if not found]
    if missing:
        return _fail("REQUIRED_FIELDS", None, "Fields not read",
                     f"Not read from the document: {', '.join(missing)}. Check the original and fill them in.")
    return _ok("REQUIRED_FIELDS", "All required fields were read.")


def _gstin_rule(code: str, field: str, who: str, value: str | None) -> Finding | None:
    if not value:
        return None
    result = check_gstin(value)
    if result.ok:
        return _ok(code, result.message.replace("GSTIN ", f"{who} GSTIN ", 1), field)
    return _fail(code, field, f"{who} GSTIN invalid", result.message.replace("GSTIN ", f"{who} GSTIN ", 1))


def supplier_gstin(c: Context) -> Finding | None:
    return _gstin_rule("SUPPLIER_GSTIN", "supplier_gstin", "Supplier", c.invoice.supplier_gstin)


def buyer_gstin(c: Context) -> Finding | None:
    return _gstin_rule("BUYER_GSTIN", "buyer_gstin", "Buyer", c.invoice.buyer_gstin)


def buyer_is_client(c: Context) -> Finding:
    inv, client = c.invoice, c.client
    if not inv.buyer_gstin:
        return _fail("BUYER_IS_CLIENT", "buyer_gstin", "Buyer GSTIN not read",
                     f"The buyer's GSTIN was not read. {client.name} ({client.gstin}) must be named on the "
                     "invoice to claim input tax credit.")
    if inv.buyer_gstin.upper() != client.gstin.upper():
        return _fail("BUYER_IS_CLIENT", "buyer_gstin", "Billed to another GSTIN",
                     f"This invoice is billed to GSTIN {inv.buyer_gstin}, but the client is {client.name} "
                     f"({client.gstin}). It may belong to another client, or the GSTIN was misread.")
    return _ok("BUYER_IS_CLIENT", f"Billed to {client.name}.", "buyer_gstin")


def place_of_supply(c: Context) -> Finding:
    inv = c.invoice
    printed = (inv.place_of_supply or "").strip()
    if not printed:
        fallback = _state_of(inv.buyer_gstin)
        if fallback:
            return _ok("PLACE_OF_SUPPLY", f"No place of supply was printed; the buyer's state {_state(fallback)} is used.",
                       "place_of_supply")
        return _fail("PLACE_OF_SUPPLY", "place_of_supply", "Place of supply not read",
                     "The place of supply was not read and the buyer's GSTIN gives no state. It is needed to "
                     "decide between CGST + SGST and IGST.")
    if printed not in STATE_CODES:
        return _fail("PLACE_OF_SUPPLY", "place_of_supply", "Unknown place of supply",
                     f"Place of supply {printed} is not a GST state code.")
    return _ok("PLACE_OF_SUPPLY", f"Place of supply is {_state(printed)}.", "place_of_supply")


def place_matches_buyer(c: Context) -> Finding | None:
    printed, buyer = (c.invoice.place_of_supply or "").strip(), _state_of(c.invoice.buyer_gstin)
    if printed not in STATE_CODES or not buyer:
        return None
    if printed != buyer:
        return _fail("POS_MATCHES_BUYER", "place_of_supply", "Place of supply differs from buyer's state",
                     f"The place of supply is {_state(printed)}, but the buyer's GSTIN is registered in "
                     f"{_state(buyer)}. That is correct only if the supply was delivered elsewhere.",
                     Severity.WARNING)
    return _ok("POS_MATCHES_BUYER", "The place of supply is the buyer's state.", "place_of_supply")


def supply_type(c: Context) -> Finding | None:
    inv = c.invoice
    supplier, pos = _state_of(inv.supplier_gstin), _place_of_supply(inv)
    if not supplier or pos not in STATE_CODES:
        return None
    cgst, sgst, igst = inv.cgst_paise or 0, inv.sgst_paise or 0, inv.igst_paise or 0
    where = f"The supplier is in {_state(supplier)} and the place of supply is {_state(pos)}"
    if supplier == pos:
        if igst > 0:
            return _fail("SUPPLY_TYPE", "igst", "IGST on an intra-state supply",
                         f"{where}, an intra-state supply, so CGST and SGST apply. IGST of {_inr(igst)} was "
                         "charged instead.")
        return _ok("SUPPLY_TYPE", "Intra-state supply: CGST and SGST apply, and no IGST was charged.", "igst")
    if cgst > 0 or sgst > 0:
        parts = [f"{name} {_inr(v)}" for name, v in (("CGST", cgst), ("SGST", sgst)) if v > 0]
        return _fail("SUPPLY_TYPE", "cgst", "CGST + SGST on an inter-state supply",
                     f"{where}, an inter-state supply, so IGST applies. {_join(parts)} "
                     f"{'was' if len(parts) == 1 else 'were'} charged instead.")
    return _ok("SUPPLY_TYPE", "Inter-state supply: IGST applies, and no CGST or SGST was charged.", "igst")


def cgst_equals_sgst(c: Context) -> Finding | None:
    cgst, sgst = c.invoice.cgst_paise or 0, c.invoice.sgst_paise or 0
    if cgst == 0 and sgst == 0:
        return None
    if abs(cgst - sgst) > SPLIT_TOLERANCE:
        return _fail("CGST_EQ_SGST", "sgst", "CGST and SGST differ",
                     f"CGST ({_inr(cgst)}) and SGST ({_inr(sgst)}) must be equal; they differ by "
                     f"{_inr(abs(cgst - sgst))}.")
    return _ok("CGST_EQ_SGST", "CGST and SGST are equal.", "sgst")


def gst_rates(c: Context) -> Finding | None:
    rated = [line for line in c.invoice.line_items if line.gst_rate_bp is not None]
    if not rated:
        return None
    odd = [line for line in rated if line.gst_rate_bp not in GST_RATES_BP]
    old = [line for line in rated if line.gst_rate_bp in WITHDRAWN_RATES_BP] \
        if c.invoice.invoice_date and c.invoice.invoice_date >= RATE_REFORM else []
    problems = []
    if odd:
        problems.append("Not a standard GST rate: " + "; ".join(
            f"line {line.line_no} shows {_pct(line.gst_rate_bp)}" for line in odd) + ". It may have been misread.")
    if old:
        problems.append("The 12% and 28% slabs were withdrawn on 22 Sep 2025 (rates are now 5%, 18% and 40%, "
                        "plus a few special rates): " + "; ".join(
                            f"line {line.line_no} shows {_pct(line.gst_rate_bp)}" for line in old)
                        + ". Check the rate, or the date of supply if it was before that day.")
    if problems:
        return _fail("GST_RATES", "line_items", "Unusual GST rate" if odd else "Withdrawn GST slab",
                     " ".join(problems), Severity.WARNING)
    return _ok("GST_RATES", "All line rates are current GST rates.", "line_items")


def tax_amount(c: Context) -> Finding | None:
    inv = c.invoice
    lines = inv.line_items
    if not lines or any(line.taxable_paise is None or line.gst_rate_bp is None for line in lines):
        return None
    by_rate: dict[int, int] = {}
    for line in lines:
        by_rate[line.gst_rate_bp] = by_rate.get(line.gst_rate_bp, 0) + line.taxable_paise
    expected = sum(_round(Decimal(amount) * bp / 10000) for bp, amount in by_rate.items())
    actual = (inv.cgst_paise or 0) + (inv.sgst_paise or 0) + (inv.igst_paise or 0)
    if inv.reverse_charge and actual == 0:
        return None
    if abs(expected - actual) > len(lines) + 1:
        rates = _join([_pct(bp) for bp in sorted(by_rate)])
        return _fail("TAX_AMOUNT", "igst" if inv.igst_paise else "cgst", "Tax does not match the rates",
                     f"Tax charged is {_inr(actual)}, but taxable value {_inr(sum(by_rate.values()))} at the line "
                     f"rates ({rates}) comes to {_inr(expected)}, a difference of {_inr(abs(expected - actual))}.")
    return _ok("TAX_AMOUNT", "Tax matches the taxable value at the line rates.", "cgst")


def line_amounts(c: Context) -> Finding | None:
    checkable = [line for line in c.invoice.line_items
                 if None not in (line.quantity, line.unit_price_paise, line.taxable_paise)]
    if not checkable:
        return None
    wrong = []
    for line in checkable:
        expected = _round(Decimal(str(line.quantity)) * line.unit_price_paise)
        if abs(expected - line.taxable_paise) > TOLERANCE:
            wrong.append(f"line {line.line_no} ({line.description[:40]}): {line.quantity:g} × "
                         f"{_inr(line.unit_price_paise)} = {_inr(expected)}, but the line shows "
                         f"{_inr(line.taxable_paise)}")
    if wrong:
        return _fail("LINE_AMOUNT", "line_items", "Line amount is not quantity × rate",
                     "Quantity × rate does not equal the line amount. " + "; ".join(wrong) + ".")
    return _ok("LINE_AMOUNT", "Every line amount equals quantity × rate.", "line_items")


def lines_sum(c: Context) -> Finding | None:
    inv = c.invoice
    lines = inv.line_items
    if not lines or inv.taxable_paise is None or any(line.taxable_paise is None for line in lines):
        return None
    total = sum(line.taxable_paise for line in lines)
    if abs(total - inv.taxable_paise) > TOLERANCE:
        return _fail("LINES_SUM", "taxable_value", "Lines do not add up to the taxable value",
                     f"The line amounts add up to {_inr(total)}, but the invoice's taxable value is "
                     f"{_inr(inv.taxable_paise)}.")
    return _ok("LINES_SUM", "Line amounts add up to the taxable value.", "taxable_value")


def grand_total(c: Context) -> Finding | None:
    inv = c.invoice
    if inv.taxable_paise is None or inv.total_paise is None:
        return None
    taxes = sum(v or 0 for v in (inv.cgst_paise, inv.sgst_paise, inv.igst_paise, inv.cess_paise))
    round_off = inv.round_off_paise or 0
    expected = inv.taxable_paise + taxes + round_off
    if abs(expected - inv.total_paise) > TOLERANCE:
        return _fail("TOTAL", "total", "Total does not add up",
                     f"Taxable value {_inr(inv.taxable_paise)} + taxes {_inr(taxes)} + round-off "
                     f"{_inr(round_off)} = {_inr(expected)}, but the invoice total is {_inr(inv.total_paise)} "
                     f"(difference {_inr(abs(expected - inv.total_paise))}).")
    return _ok("TOTAL", "Taxable value, taxes and round-off add up to the total.", "total")


def round_off(c: Context) -> Finding | None:
    value = c.invoice.round_off_paise
    if value is None:
        return None
    if abs(value) > TOLERANCE:
        return _fail("ROUND_OFF", "round_off", "Large round-off",
                     f"The round-off of {_inr(value)} is more than ₹1; invoices round to the nearest rupee.",
                     Severity.WARNING)
    return _ok("ROUND_OFF", "Round-off is within ₹1.", "round_off")


def invoice_date(c: Context) -> Finding | None:
    value = c.invoice.invoice_date
    if value is None:
        return None
    if value > c.today:
        return _fail("INVOICE_DATE", "invoice_date", "Date in the future",
                     f"The invoice date {value:%d %b %Y} is after today ({c.today:%d %b %Y}).")
    if value < GST_START:
        return _fail("INVOICE_DATE", "invoice_date", "Date before GST",
                     f"The invoice date {value:%d %b %Y} is before GST began on 1 Jul 2017; the year may be misread.")
    return _ok("INVOICE_DATE", "The invoice date is valid.", "invoice_date")


def _earlier(invoices: list[Invoice]) -> str:
    return _join([f"#{o.id} ({o.document.original_filename})" for o in invoices])


def duplicate_invoice(c: Context) -> Finding | None:
    inv = c.invoice
    if not inv.supplier_gstin or not normalize_number(inv.invoice_number):
        return None
    if c.duplicates:
        return _fail("DUPLICATE", "invoice_number", "Duplicate invoice",
                     f"Invoice {inv.invoice_number} from GSTIN {inv.supplier_gstin} is already in this client's "
                     f"inbox as {_earlier(c.duplicates)}.")
    return _ok("DUPLICATE", "No other invoice with this supplier and number this financial year.",
               "invoice_number")


def lookalike_invoice(c: Context) -> Finding | None:
    if c.duplicates or not c.lookalikes:
        return None
    return _fail("LOOKALIKE", "total", "May be a duplicate",
                 f"Same date and total as {_earlier(c.lookalikes)}, with the same supplier or invoice number. "
                 "It may be the same invoice read differently.", Severity.WARNING)


def reader_confidence(c: Context) -> Finding | None:
    if not confidence_map(c.invoice):
        return None
    unsure = low_confidence_fields(c.invoice)
    if unsure:
        text = ", ".join(f"{LABELS.get(f, f)} ({round(v * 100)}%)" for f, v in unsure.items())
        return _fail("READER_UNSURE", None, "Reader unsure",
                     f"The reader was not sure about: {text}. Check them against the document.", Severity.WARNING)
    return _ok("READER_UNSURE", "The reader was confident about every field.")


def pan_type(c: Context) -> Finding | None:
    bad = []
    for who, gstin in (("supplier", c.invoice.supplier_gstin), ("buyer", c.invoice.buyer_gstin)):
        if gstin and len(gstin) == 15 and gstin[5].isalpha() and gstin[5].upper() not in PAN_HOLDER_TYPES:
            bad.append(f"the {who}'s GSTIN {gstin} has {gstin[5]} as the holder type")
    checked = [g for g in (c.invoice.supplier_gstin, c.invoice.buyer_gstin) if g and len(g) == 15]
    if not checked:
        return None
    if bad:
        return _fail("PAN_TYPE", "supplier_gstin", "GSTIN holder type invalid",
                     f"The PAN inside a GSTIN has a holder type letter, one of {', '.join(PAN_HOLDER_TYPES)}; "
                     + _join(bad) + ". The GSTIN may be misread.", Severity.WARNING)
    return _ok("PAN_TYPE", "The PAN inside each GSTIN has a valid holder type.", "supplier_gstin")


def reverse_charge(c: Context) -> Finding | None:
    inv = c.invoice
    if not inv.reverse_charge:
        return None
    tax = (inv.cgst_paise or 0) + (inv.sgst_paise or 0) + (inv.igst_paise or 0)
    if tax > 0:
        return _fail("REVERSE_CHARGE", "igst" if inv.igst_paise else "cgst", "GST charged under reverse charge",
                     f"The invoice is marked reverse charge, so the client pays the GST, yet it shows GST of "
                     f"{_inr(tax)}. One of the two is wrong.", Severity.WARNING)
    return _ok("REVERSE_CHARGE", "Reverse charge: no GST is charged on the invoice. The client pays the tax "
               "and can claim it as input tax credit.", "igst")


def composition_supplier(c: Context) -> Finding | None:
    text = c.text or ""
    inv = c.invoice
    tax = (inv.cgst_paise or 0) + (inv.sgst_paise or 0) + (inv.igst_paise or 0)
    if COMPOSITION_TEXT.search(text):
        if tax > 0:
            return _fail("COMPOSITION", "igst" if inv.igst_paise else "cgst", "Composition supplier charged GST",
                         f"The document says the supplier is under the composition scheme, which cannot collect "
                         f"GST, but it shows GST of {_inr(tax)}.")
        return _fail("COMPOSITION", None, "Composition supplier: no ITC",
                     "The document says the supplier is under the composition scheme. It cannot collect GST, so "
                     "the client cannot claim input tax credit on this purchase.", Severity.WARNING)
    if BILL_OF_SUPPLY_TEXT.search(text) and tax > 0:
        return _fail("COMPOSITION", None, "Bill of supply shows GST",
                     f"The document is a bill of supply, which carries no tax, yet it shows GST of {_inr(tax)}. "
                     "It may be an invoice-cum-bill of supply, or from a composition supplier.", Severity.WARNING)
    return None


def cess(c: Context) -> Finding | None:
    amount, when = c.invoice.cess_paise, c.invoice.invoice_date
    if not amount or when is None or when < TOBACCO_CESS_END:
        return None
    return _fail("CESS", "cess", "Cess after 1 Feb 2026",
                 f"A cess of {_inr(amount)} is charged on an invoice dated {when:%d %b %Y}. The GST compensation "
                 "cess on tobacco and pan masala ended on 1 Feb 2026 (replaced by excise duty and a health cess "
                 "outside the GST invoice). Check the amount.", Severity.WARNING)


def invoice_number_format(c: Context) -> Finding | None:
    number = c.invoice.invoice_number
    if not number:
        return None
    problems = []
    if len(number) > 16:
        problems.append(f"it has {len(number)} characters and the limit is 16")
    if re.search(r"[^A-Za-z0-9/-]", number):
        problems.append("it has characters other than letters, numbers, hyphen and slash")
    if problems:
        return _fail("INVOICE_NUMBER", "invoice_number", "Invoice number format",
                     f"Invoice number {number} does not follow GST Rule 46: {' and '.join(problems)}.",
                     Severity.WARNING)
    return _ok("INVOICE_NUMBER", "The invoice number follows GST Rule 46.", "invoice_number")


def hsn_sac_format(c: Context) -> Finding | None:
    coded = [line for line in c.invoice.line_items if line.hsn_sac]
    if not coded:
        return None
    problems = []
    for line in coded:
        code = re.sub(r"\s", "", line.hsn_sac)
        if not code.isdigit() or len(code) not in (4, 6, 8):
            problems.append(f"line {line.line_no} has {line.hsn_sac!r}, which is not a 4, 6 or 8 digit code")
        elif code.startswith("99") and len(code) != 6:
            problems.append(f"line {line.line_no} has {code}, but service (SAC) codes have 6 digits")
    if problems:
        return _fail("HSN_SAC", "line_items", "HSN/SAC code format", "; ".join(problems) + ". It may be misread.",
                     Severity.WARNING)
    return _ok("HSN_SAC", "Every HSN/SAC code has a valid length.", "line_items")


def itc_time_limit(c: Context) -> Finding | None:
    value = c.invoice.invoice_date
    if value is None:
        return None
    year_start = value.year if value.month >= 4 else value.year - 1
    deadline = date(year_start + 1, 11, 30)
    if c.today > deadline:
        return _fail("ITC_DEADLINE", "invoice_date", "ITC deadline passed",
                     f"The last date to claim input tax credit on this invoice was {deadline:%d %b %Y} "
                     "(Section 16(4): 30 November after the financial year ends, or the annual return if filed "
                     "earlier).", Severity.WARNING)
    return _ok("ITC_DEADLINE", f"Input tax credit on this invoice can be claimed until {deadline:%d %b %Y}.",
               "invoice_date")


RULES = [
    required_fields, supplier_gstin, buyer_gstin, pan_type, buyer_is_client, place_of_supply, place_matches_buyer,
    supply_type, cgst_equals_sgst, reverse_charge, composition_supplier, gst_rates, tax_amount, line_amounts,
    lines_sum, grand_total, round_off, cess, invoice_number_format, hsn_sac_format, invoice_date, itc_time_limit,
    duplicate_invoice, lookalike_invoice, reader_confidence,
]


def validate(context: Context) -> list[Finding]:
    return [finding for rule in RULES if (finding := rule(context)) is not None]


def normalize_number(number: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (number or "").upper())


def find_duplicates(session: Session, invoice: Invoice) -> tuple[list[Invoice], list[Invoice]]:
    """Earlier invoices of the same client and financial year that repeat this one: exact, then look-alikes."""
    scope = [Invoice.client_id == invoice.client_id, Invoice.id < (invoice.id or sys.maxsize),
             Invoice.status != InvoiceStatus.REJECTED]
    if invoice.financial_year_id is not None:
        scope.append(Invoice.financial_year_id == invoice.financial_year_id)
    number = normalize_number(invoice.invoice_number)

    exact: list[Invoice] = []
    if invoice.supplier_gstin and number:
        same_supplier = session.scalars(select(Invoice).where(*scope, Invoice.supplier_gstin == invoice.supplier_gstin))
        exact = [o for o in same_supplier if normalize_number(o.invoice_number) == number]

    similar: list[Invoice] = []
    if invoice.total_paise is not None and invoice.invoice_date is not None:
        same_day_and_total = session.scalars(select(Invoice).where(
            *scope, Invoice.total_paise == invoice.total_paise, Invoice.invoice_date == invoice.invoice_date))
        similar = [o for o in same_day_and_total if o not in exact and (
            (invoice.supplier_gstin and o.supplier_gstin == invoice.supplier_gstin)
            or (number and normalize_number(o.invoice_number) == number))]
    return exact, similar


def failed_results(invoice: Invoice) -> list[ValidationResult]:
    """Stored failed checks, errors before warnings."""
    return sorted((r for r in invoice.validation_results if not r.passed), key=lambda r: r.severity != Severity.ERROR)


def run_validation(session: Session, invoice: Invoice, today: date | None = None) -> list[Finding]:
    """Check the invoice, replace its stored results and route it to review or ready (approved stays approved)."""
    client = session.get(Client, invoice.client_id)
    exact, similar = find_duplicates(session, invoice)
    text = invoice.document.raw_text if invoice.document is not None else None
    findings = validate(Context(invoice, client, today or date.today(), exact, similar, text))

    invoice.validation_results.clear()
    invoice.validation_results.extend(
        ValidationResult(client_id=invoice.client_id, rule_code=f.code, passed=f.passed, severity=f.severity,
                         field=f.field, label=f.label, message=f.message) for f in findings)
    failed = [f for f in findings if not f.passed]
    if invoice.status in (InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.READY):
        invoice.status = InvoiceStatus.NEEDS_REVIEW if failed else InvoiceStatus.READY

    summary = f"{len(failed)} of {len(findings)} checks failed: " + ", ".join(f.code for f in failed) if failed \
        else f"all {len(findings)} checks passed"
    session.add(AuditLog(client_id=invoice.client_id, action="validate", entity_type="invoice",
                         entity_id=invoice.id, new_value=summary))
    return findings
