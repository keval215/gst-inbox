import json
from datetime import date

from app.models import Invoice, Severity
from app.services.validation import Context, validate
from tests.helpers import (
    BUYER_29, OTHER_29, SUPPLIER_27, TODAY, earlier, inter_state, intra_state, line, make_client,
)


def run(invoice, duplicates=(), lookalikes=()):
    return validate(Context(invoice, make_client(), TODAY, list(duplicates), list(lookalikes)))


def failed(invoice, **kwargs):
    return {f.code: f for f in run(invoice, **kwargs) if not f.passed}


def test_clean_inter_state_invoice_passes_every_rule():
    assert failed(inter_state()) == {}


def test_clean_intra_state_invoice_passes_every_rule():
    assert failed(intra_state()) == {}


def test_empty_invoice_does_not_crash():
    result = failed(Invoice(client_id=1, document_id=1))
    assert "REQUIRED_FIELDS" in result and "BUYER_IS_CLIENT" in result


def test_missing_fields_are_listed():
    message = failed(inter_state(invoice_number=None, total_paise=None))["REQUIRED_FIELDS"].message
    assert "invoice number" in message and "total" in message


def test_ocr_noise_is_not_a_supplier_name():
    assert "supplier name" in failed(inter_state(supplier_name="|"))["REQUIRED_FIELDS"].message


def test_supplier_gstin_checksum():
    bad = SUPPLIER_27[:14] + ("0" if SUPPLIER_27[14] != "0" else "1")
    message = failed(inter_state(supplier_gstin=bad))["SUPPLIER_GSTIN"].message
    assert message.startswith("Supplier GSTIN") and "checksum" in message


def test_buyer_gstin_checksum_is_reported_separately_from_client_match():
    bad = BUYER_29[:14] + ("0" if BUYER_29[14] != "0" else "1")
    result = failed(inter_state(buyer_gstin=bad))
    assert "BUYER_GSTIN" in result and "BUYER_IS_CLIENT" in result


def test_invoice_billed_to_another_gstin():
    message = failed(inter_state(buyer_gstin=OTHER_29))["BUYER_IS_CLIENT"].message
    assert OTHER_29 in message and "Kaveri Hardware" in message


def test_missing_buyer_gstin():
    assert "not read" in failed(inter_state(buyer_gstin=None))["BUYER_IS_CLIENT"].message


def test_unknown_place_of_supply():
    assert "not a GST state code" in failed(inter_state(place_of_supply="28"))["PLACE_OF_SUPPLY"].message


def test_unprinted_place_of_supply_uses_the_buyer_state():
    assert failed(inter_state(place_of_supply=None)) == {}


def test_place_of_supply_unlike_buyer_state_is_a_warning():
    assert failed(inter_state(place_of_supply="27"))["POS_MATCHES_BUYER"].severity == Severity.WARNING


def test_igst_on_an_intra_state_supply():
    message = failed(intra_state(cgst_paise=None, sgst_paise=None, igst_paise=18000))["SUPPLY_TYPE"].message
    assert "intra-state" in message and "CGST and SGST apply" in message and "IGST of ₹180.00" in message


def test_cgst_and_sgst_on_an_inter_state_supply():
    message = failed(inter_state(igst_paise=None, cgst_paise=9000, sgst_paise=9000))["SUPPLY_TYPE"].message
    assert "inter-state" in message and "CGST ₹90.00 and SGST ₹90.00" in message


def test_unequal_cgst_and_sgst():
    message = failed(intra_state(sgst_paise=10000, total_paise=119000))["CGST_EQ_SGST"].message
    assert "CGST (₹90.00) and SGST (₹100.00)" in message and "₹10.00" in message


def test_cgst_and_sgst_may_differ_by_a_paisa():
    assert "CGST_EQ_SGST" not in failed(intra_state(sgst_paise=9001, total_paise=118001))


def test_tax_does_not_match_the_line_rate():
    message = failed(inter_state(igst_paise=12000, total_paise=112000))["TAX_AMOUNT"].message
    assert "Tax charged is ₹120.00" in message and "(18%)" in message and "comes to ₹180.00" in message


def test_tax_is_checked_per_rate_across_mixed_lines():
    lines = [line(1, qty=10, amount=100000, rate=1800), line(2, qty=10, amount=100000, rate=500)]
    ok = inter_state(taxable_paise=200000, igst_paise=23000, total_paise=223000, line_items=lines)
    assert failed(ok) == {}
    wrong = inter_state(taxable_paise=200000, igst_paise=36000, total_paise=236000, line_items=lines)
    assert "TAX_AMOUNT" in failed(wrong)


def test_line_amount_is_not_quantity_times_rate():
    bad = inter_state(line_items=[line(amount=110000)], taxable_paise=110000, igst_paise=19800, total_paise=129800)
    message = failed(bad)["LINE_AMOUNT"].message
    assert "line 1 (Steel rod): 10 × ₹100.00 = ₹1,000.00, but the line shows ₹1,100.00" in message


def test_line_amount_tolerates_a_rupee_of_rounding():
    ok = inter_state(line_items=[line(qty=3, price=3333, amount=10000)], taxable_paise=10000, igst_paise=1800,
                     total_paise=11800)
    assert "LINE_AMOUNT" not in failed(ok)


def test_lines_must_add_up_to_the_taxable_value():
    lines = [line(1, qty=6, amount=60000), line(2, qty=5, amount=50000)]
    message = failed(inter_state(line_items=lines, igst_paise=19800, total_paise=119800))["LINES_SUM"].message
    assert "₹1,100.00" in message and "₹1,000.00" in message


def test_grand_total_that_does_not_add_up():
    message = failed(inter_state(total_paise=128000))["TOTAL"].message
    assert "₹1,000.00 + taxes ₹180.00 + round-off ₹0.00 = ₹1,180.00" in message and "₹1,280.00" in message


def test_unprinted_round_off_within_a_rupee_is_accepted():
    assert "TOTAL" not in failed(inter_state(round_off_paise=None, total_paise=118050))


def test_round_off_over_a_rupee_is_a_warning():
    assert failed(inter_state(round_off_paise=250, total_paise=118250))["ROUND_OFF"].severity == Severity.WARNING


def test_invoice_dated_in_the_future():
    assert "05 Jan 2027" in failed(inter_state(invoice_date=date(2027, 1, 5)))["INVOICE_DATE"].message


def test_unusual_gst_rate_is_a_warning():
    bad = inter_state(line_items=[line(rate=1700)], igst_paise=17000, total_paise=117000)
    assert failed(bad)["GST_RATES"].severity == Severity.WARNING


def test_reader_confidence_is_reported_when_known():
    invoice = inter_state(field_confidence=json.dumps({"invoice_date": 0.7, "total": 0.99}))
    assert "date (70%)" in failed(invoice)["READER_UNSURE"].message
    assert all(f.code != "READER_UNSURE" for f in run(inter_state()))


def test_duplicate_invoice_names_the_earlier_one():
    message = failed(inter_state(), duplicates=[earlier(5)])["DUPLICATE"].message
    assert "SS/26-27/0001" in message and SUPPLIER_27 in message and "#5 (earlier.pdf)" in message


def test_lookalike_is_a_warning_and_not_shown_with_an_exact_duplicate():
    assert failed(inter_state(), lookalikes=[earlier(5)])["LOOKALIKE"].severity == Severity.WARNING
    both = failed(inter_state(), duplicates=[earlier(5)], lookalikes=[earlier(6)])
    assert "LOOKALIKE" not in both
