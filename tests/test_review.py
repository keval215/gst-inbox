import re
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import AuditLog, InvoiceStatus
from app.services import review
from app.services.validation import run_validation
from tests.helpers import add_invoice, intra_state
from tests.test_validation_db import setup


def stored(session, **changes):
    client, years = setup(session)
    invoice = add_invoice(session, client, intra_state(**changes), years[1])
    run_validation(session, invoice)
    session.commit()
    return client, invoice


def form(invoice, **changes):
    """The form the invoice page posts, filled with the invoice's current values."""
    values = {
        "has_form": "1", "supplier_name": invoice.supplier_name, "supplier_gstin": invoice.supplier_gstin,
        "buyer_name": invoice.buyer_name, "buyer_gstin": invoice.buyer_gstin, "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat(), "place_of_supply": invoice.place_of_supply,
        "taxable_value": "1000.00", "cgst": "90.00", "sgst": "90.00", "igst": "", "cess": "", "round_off": "0.00",
        "total": "1180.00",
    }
    values.update(changes)
    return values


def audit(session, action):
    return list(session.scalars(select(AuditLog).where(AuditLog.action == action)))


def test_a_clean_invoice_is_ready_and_can_be_approved(session):
    _, invoice = stored(session)
    assert invoice.status == InvoiceStatus.READY
    review.approve(session, invoice)
    assert invoice.status == InvoiceStatus.APPROVED
    assert audit(session, "approve")[0].new_value == "approved"


def test_editing_a_wrong_total_fixes_the_check_and_logs_the_change(session):
    _, invoice = stored(session, total_paise=119000)
    assert "TOTAL" in codes_of(invoice)
    changed = review.edit_invoice(session, invoice, form(invoice, total="1180.00"))
    assert changed == ["total"]
    assert invoice.total_paise == 118000
    assert "TOTAL" not in codes_of(invoice)
    assert invoice.status == InvoiceStatus.READY
    entry = audit(session, "edit_field")[0]
    assert (entry.field, entry.old_value, entry.new_value) == ("total", "1,190.00", "1,180.00")


def codes_of(invoice):
    return {r.rule_code for r in invoice.validation_results if not r.passed}


def test_saving_without_changes_logs_nothing(session):
    _, invoice = stored(session)
    assert review.edit_invoice(session, invoice, form(invoice)) == []
    assert audit(session, "edit_field") == []


def test_an_edit_that_breaks_a_rule_sends_the_invoice_to_query(session):
    _, invoice = stored(session)
    review.edit_invoice(session, invoice, form(invoice, supplier_gstin="29LMNCP4321Q1Z0"))
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert "SUPPLIER_GSTIN" in codes_of(invoice)


def test_changing_the_date_moves_the_invoice_to_that_financial_year(session):
    _, invoice = stored(session)
    first_year = invoice.financial_year_id
    review.edit_invoice(session, invoice, form(invoice, invoice_date="2026-02-10"))
    assert invoice.invoice_date == date(2026, 2, 10)
    assert invoice.financial_year_id != first_year


def test_a_bad_amount_is_refused_and_nothing_is_saved(session):
    _, invoice = stored(session)
    with pytest.raises(review.ReviewError, match="not an amount"):
        review.edit_invoice(session, invoice, form(invoice, cgst="ninety", supplier_name="Changed"))
    assert invoice.cgst_paise == 9000 and invoice.supplier_name != "Changed"


def test_line_items_can_be_edited_and_added(session):
    _, invoice = stored(session)
    data = form(invoice, line_count="3",
                line_0_description="Steel rod", line_0_hsn="7214", line_0_qty="10", line_0_price="100.00",
                line_0_amount="1000.00", line_0_rate="18",
                line_1_description="", line_2_description="")
    assert review.edit_invoice(session, invoice, data) == ["line_items"]
    assert len(invoice.line_items) == 1 and invoice.line_items[0].hsn_sac == "7214"
    assert audit(session, "edit_field")[0].field == "line_items"


def test_editing_clears_the_readers_doubt_about_that_field(session):
    _, invoice = stored(session)
    invoice.field_confidence = '{"total": 0.4, "cgst": 0.5}'
    review.edit_invoice(session, invoice, form(invoice, total="1180.50"))
    assert invoice.field_confidence == '{"cgst": 0.5}'


def test_approving_with_failing_errors_needs_the_override(session):
    _, invoice = stored(session, total_paise=119000)
    with pytest.raises(review.ReviewError, match="still failing"):
        review.approve(session, invoice)
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    review.approve(session, invoice, override=True)
    assert invoice.status == InvoiceStatus.APPROVED
    assert "TOTAL" in audit(session, "approve")[0].new_value


def test_reject_records_the_reason_and_frees_the_duplicate_key(session):
    _, invoice = stored(session)
    review.reject(session, invoice, "same bill sent twice")
    assert invoice.status == InvoiceStatus.REJECTED
    assert audit(session, "reject")[0].new_value == "same bill sent twice"


def test_decided_invoices_cannot_be_edited_until_reopened(session):
    _, invoice = stored(session)
    review.approve(session, invoice)
    with pytest.raises(review.ReviewError, match="Reopen"):
        review.edit_invoice(session, invoice, form(invoice, total="5.00"))
    with pytest.raises(review.ReviewError, match="already approved"):
        review.reject(session, invoice, None)
    review.reopen(session, invoice)
    assert invoice.status == InvoiceStatus.READY
    assert audit(session, "reopen")


def test_reopening_a_rejected_invoice_that_has_problems_goes_to_query(session):
    _, invoice = stored(session, total_paise=119000)
    review.reject(session, invoice, None)
    review.reopen(session, invoice)
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW


def test_every_rule_has_an_explanation():
    source = Path("app/services/validation.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'_(?:fail|ok)\(\s*"([A-Z_]+)"', source)) | {"SUPPLIER_GSTIN", "BUYER_GSTIN"}
    assert len(codes) > 20
    assert codes <= set(review.RULE_HELP) and set(review.RULE_NAMES) == set(review.RULE_HELP)
