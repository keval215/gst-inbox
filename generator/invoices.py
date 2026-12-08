"""Build invoice data with correct GST arithmetic, then plant one error."""

import random
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.services.gstin import CHARSET, checksum_char
from generator.catalog import ITEMS, Company

# Planted error types and the validation rule each one should trigger.
ERROR_TYPES = {
    "gstin_checksum": "Supplier GSTIN has a wrong check character.",
    "tax_split_mismatch": "CGST and SGST are not equal on an intra-state invoice.",
    "wrong_tax_type": "IGST charged although supplier state equals place of supply (or CGST+SGST on an inter-state supply).",
    "tax_amount_mismatch": "Tax amount does not match taxable value times the printed GST rate.",
    "line_total_mismatch": "A line amount is not quantity times unit price.",
    "wrong_grand_total": "Grand total is not taxable value plus taxes plus round-off.",
    "duplicate": "Same supplier GSTIN and invoice number as an earlier invoice for this client.",
}


@dataclass
class Line:
    description: str
    hsn_sac: str
    quantity: int
    unit_price_paise: int
    taxable_paise: int
    gst_rate_bp: int


@dataclass
class PrintedInvoice:
    sample_id: str
    supplier: Company
    supplier_gstin_printed: str
    buyer: Company
    invoice_number: str
    invoice_date: date
    place_of_supply: str
    lines: list[Line]
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    igst_paise: int
    round_off_paise: int
    total_paise: int
    planted_errors: list[str] = field(default_factory=list)
    duplicate_of: str | None = None


def _pct(amount_paise: int, rate_bp: int) -> int:
    """amount x rate, rounded half-up to the paisa."""
    value = Decimal(amount_paise) * Decimal(rate_bp) / Decimal(10000)
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_taxes(lines: list[Line], intra_state: bool) -> tuple[int, int, int]:
    """Tax per rate group (as most billing software prints it)."""
    by_rate: dict[int, int] = {}
    for line in lines:
        by_rate[line.gst_rate_bp] = by_rate.get(line.gst_rate_bp, 0) + line.taxable_paise
    cgst = sgst = igst = 0
    for rate_bp, taxable in by_rate.items():
        if intra_state:
            half = _pct(taxable, rate_bp // 2)
            cgst += half
            sgst += half
        else:
            igst += _pct(taxable, rate_bp)
    return cgst, sgst, igst


def round_to_rupee(paise: int) -> tuple[int, int]:
    """Grand total rounded to the nearest rupee, and the round-off that gets there."""
    rounded = int((Decimal(paise) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) * 100
    return rounded, rounded - paise


def finish_totals(inv: PrintedInvoice) -> None:
    """Set the grand total from the printed taxable value and taxes."""
    before = inv.taxable_paise + inv.cgst_paise + inv.sgst_paise + inv.igst_paise
    inv.total_paise, inv.round_off_paise = round_to_rupee(before)


def make_clean_invoice(
    rng: random.Random, sample_id: str, supplier: Company, buyer: Company, number: str, when: date
) -> PrintedInvoice:
    lines = []
    for item in rng.sample(ITEMS, k=rng.randint(1, 5)):
        qty = rng.choice([1, 1, 2, 3, 5, 10, 12, 20, 25, 50, 100])
        price = rng.randint(item.min_price_paise, item.max_price_paise)
        lines.append(Line(item.description, item.hsn_sac, qty, price, qty * price, item.gst_rate_bp))

    # Goods are delivered to the buyer, so the place of supply is the buyer's state.
    pos = buyer.state_code
    cgst, sgst, igst = compute_taxes(lines, intra_state=supplier.state_code == pos)
    inv = PrintedInvoice(
        sample_id=sample_id, supplier=supplier, supplier_gstin_printed=supplier.gstin, buyer=buyer,
        invoice_number=number, invoice_date=when, place_of_supply=pos, lines=lines,
        taxable_paise=sum(l.taxable_paise for l in lines), cgst_paise=cgst, sgst_paise=sgst,
        igst_paise=igst, round_off_paise=0, total_paise=0,
    )
    finish_totals(inv)
    return inv


def _break_checksum(gstin: str, rng: random.Random) -> str:
    right = checksum_char(gstin[:14])
    wrong = rng.choice([c for c in CHARSET if c != right])
    return gstin[:14] + wrong


def plant_error(inv: PrintedInvoice, error: str, rng: random.Random) -> bool:
    """Plant one error so exactly one rule fails; False if it does not fit this invoice."""
    intra = inv.supplier.state_code == inv.place_of_supply

    if error == "gstin_checksum":
        inv.supplier_gstin_printed = _break_checksum(inv.supplier.gstin, rng)

    elif error == "tax_split_mismatch":
        if not intra:
            return False
        inv.sgst_paise += rng.choice([1, 5, 10, 50, 100]) * 100
        finish_totals(inv)

    elif error == "wrong_tax_type":
        if intra:
            inv.igst_paise, inv.cgst_paise, inv.sgst_paise = inv.cgst_paise + inv.sgst_paise, 0, 0
        else:
            half = inv.igst_paise // 2
            inv.cgst_paise, inv.sgst_paise, inv.igst_paise = half, inv.igst_paise - half, 0
        finish_totals(inv)

    elif error == "tax_amount_mismatch":
        # Tax worked out at a lower slab than the rate printed on the lines.
        wrong_rate = {2800: 1800, 1800: 1200, 1200: 500, 500: 300}
        wrong_lines = [replace(l, gst_rate_bp=wrong_rate[l.gst_rate_bp]) for l in inv.lines]
        inv.cgst_paise, inv.sgst_paise, inv.igst_paise = compute_taxes(wrong_lines, intra)
        finish_totals(inv)

    elif error == "line_total_mismatch":
        line = rng.choice(inv.lines)
        # Off by a round amount, as when a digit is mistyped.
        line.taxable_paise += rng.choice([100, 1000, 9000]) * 100
        # The invoice totals follow the wrong line, as a careless biller would.
        inv.taxable_paise = sum(l.taxable_paise for l in inv.lines)
        inv.cgst_paise, inv.sgst_paise, inv.igst_paise = compute_taxes(inv.lines, intra)
        finish_totals(inv)

    elif error == "wrong_grand_total":
        inv.total_paise += rng.choice([100, 900, 1000, 10000]) * 100

    else:
        raise ValueError(f"Unknown error type {error}")

    inv.planted_errors.append(error)
    return True


def make_duplicate(rng: random.Random, sample_id: str, original: PrintedInvoice) -> PrintedInvoice:
    """A second copy of an invoice the client already sent (a resend or a re-scan)."""
    dup = replace(
        original,
        sample_id=sample_id,
        lines=[replace(l) for l in original.lines],
        planted_errors=["duplicate"],
        duplicate_of=original.sample_id,
    )
    return dup


def random_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))
