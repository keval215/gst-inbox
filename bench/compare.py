"""Compare extracted fields with a truth file, field by field."""

import re

from app.money import to_paise
from app.services.extraction import ExtractedInvoice

AMOUNT_FIELDS = ["taxable_value", "cgst", "sgst", "igst", "round_off", "total"]
TEXT_FIELDS = ["supplier_name", "supplier_gstin", "buyer_name", "buyer_gstin", "invoice_number", "place_of_supply"]
ALL_FIELDS = TEXT_FIELDS + ["invoice_date"] + AMOUNT_FIELDS + ["line_items"]


def _norm(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().casefold()


def field_matches(field: str, truth: dict, got: ExtractedInvoice) -> bool:
    expected = truth[field]
    actual = getattr(got, field)
    if field in AMOUNT_FIELDS:
        # A zero tax line is often not printed at all, so "not read" equals 0.00.
        return (to_paise(actual) or 0) == (to_paise(expected) or 0)
    if field == "invoice_date":
        return actual is not None and actual.isoformat() == expected
    if field == "line_items":
        if len(actual) != len(expected):
            return False
        return all(
            to_paise(a.taxable_value) == to_paise(e["taxable_value"]) and (a.hsn_sac or "") == e["hsn_sac"]
            for a, e in zip(actual, expected)
        )
    return _norm(actual) == _norm(expected)


def compare(truth_fields: dict, got: ExtractedInvoice) -> dict[str, bool]:
    return {f: field_matches(f, truth_fields, got) for f in ALL_FIELDS}
