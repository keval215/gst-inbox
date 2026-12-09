from datetime import date

from sqlalchemy import select

from app.models import AuditLog, Client, FinancialYear, InvoiceStatus
from app.services.validation import run_validation
from tests.helpers import BUYER_29, TODAY, add_invoice, inter_state, line, make_client


def setup(session):
    client = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
    session.add(client)
    session.flush()
    years = [FinancialYear(client_id=client.id, label=label, start_date=date(y, 4, 1), end_date=date(y + 1, 3, 31))
             for label, y in (("2025-26", 2025), ("2026-27", 2026))]
    session.add_all(years)
    session.flush()
    return client, years


def codes(findings):
    return {f.code for f in findings if not f.passed}


def test_same_supplier_and_number_in_one_year_is_a_duplicate(session):
    client, (_, fy) = setup(session)
    first = add_invoice(session, client, inter_state(invoice_number="SS/26-27/0001"), fy, "first.pdf")
    second = add_invoice(session, client, inter_state(invoice_number="ss 26-27 0001"), fy, "second.pdf")

    assert codes(run_validation(session, first, TODAY)) == set()
    result = run_validation(session, second, TODAY)
    assert "DUPLICATE" in codes(result)
    assert f"#{first.id} (first.pdf)" in next(f for f in result if f.code == "DUPLICATE").message


def test_the_same_number_in_another_financial_year_is_not_a_duplicate(session):
    client, (old, new) = setup(session)
    add_invoice(session, client, inter_state(invoice_date=date(2025, 7, 1)), old, "old.pdf")
    second = add_invoice(session, client, inter_state(), new, "new.pdf")
    assert "DUPLICATE" not in codes(run_validation(session, second, TODAY))


def test_a_rejected_original_does_not_count(session):
    client, (_, fy) = setup(session)
    first = add_invoice(session, client, inter_state(), fy)
    first.status = InvoiceStatus.REJECTED
    second = add_invoice(session, client, inter_state(), fy)
    assert "DUPLICATE" not in codes(run_validation(session, second, TODAY))


def test_another_clients_invoice_is_never_a_duplicate(session):
    client, (_, fy) = setup(session)
    other = Client(name="Other", gstin=make_client().gstin[:2] + "AAACA0000A1Z5", state_code="29")
    session.add(other)
    session.flush()
    other_fy = FinancialYear(client_id=other.id, label="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
    session.add(other_fy)
    session.flush()
    add_invoice(session, other, inter_state(), other_fy, "theirs.pdf")
    mine = add_invoice(session, client, inter_state(), fy, "mine.pdf")
    assert "DUPLICATE" not in codes(run_validation(session, mine, TODAY))
    assert "LOOKALIKE" not in codes(run_validation(session, mine, TODAY))


def test_same_date_and_total_with_another_number_is_a_lookalike(session):
    client, (_, fy) = setup(session)
    add_invoice(session, client, inter_state(invoice_number="SS/26-27/0001"), fy, "first.pdf")
    second = add_invoice(session, client, inter_state(invoice_number="SS/26-27/0002"), fy, "second.pdf")
    result = codes(run_validation(session, second, TODAY))
    assert "LOOKALIKE" in result and "DUPLICATE" not in result


def test_different_total_is_neither(session):
    client, (_, fy) = setup(session)
    add_invoice(session, client, inter_state(invoice_number="SS/26-27/0001"), fy)
    second = add_invoice(session, client, inter_state(
        invoice_number="SS/26-27/0002", taxable_paise=200000, igst_paise=36000, total_paise=236000,
        line_items=[line(qty=20, amount=200000)]), fy)
    assert codes(run_validation(session, second, TODAY)) == set()


def test_clean_invoice_is_ready_and_failing_one_needs_review(session):
    client, (_, fy) = setup(session)
    good = add_invoice(session, client, inter_state(), fy)
    bad = add_invoice(session, client, inter_state(invoice_number="SS/26-27/0002", total_paise=999999), fy)
    run_validation(session, good, TODAY)
    run_validation(session, bad, TODAY)
    assert good.status == InvoiceStatus.READY
    assert bad.status == InvoiceStatus.NEEDS_REVIEW


def test_rerunning_replaces_results_and_keeps_an_approved_status(session):
    client, (_, fy) = setup(session)
    invoice = add_invoice(session, client, inter_state(total_paise=999999), fy)
    first = run_validation(session, invoice, TODAY)
    invoice.status = InvoiceStatus.APPROVED
    invoice.total_paise = 118000
    run_validation(session, invoice, TODAY)
    session.flush()

    assert len(invoice.validation_results) == len(first)
    assert all(r.passed for r in invoice.validation_results)
    assert invoice.status == InvoiceStatus.APPROVED


def test_results_and_audit_entry_are_stored(session):
    client, (_, fy) = setup(session)
    invoice = add_invoice(session, client, inter_state(total_paise=999999), fy)
    run_validation(session, invoice, TODAY)
    session.flush()
    stored = {r.rule_code: r for r in invoice.validation_results}
    assert not stored["TOTAL"].passed and stored["TOTAL"].label == "Total does not add up"
    assert stored["SUPPLIER_GSTIN"].passed
    audit = session.scalars(select(AuditLog).where(AuditLog.action == "validate")).one()
    assert "TOTAL" in audit.new_value and audit.entity_id == invoice.id
