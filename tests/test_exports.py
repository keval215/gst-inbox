import xml.etree.ElementTree as ET
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AuditLog, Client, FinancialYear, InvoiceStatus
from app.services import exports
from app.services.validation import run_validation
from tests.helpers import BUYER_29, add_invoice, inter_state, intra_state, make_user, sign_in


def approved(session, client, fy, name, status=InvoiceStatus.APPROVED, **changes):
    invoice = add_invoice(session, client, intra_state(**changes), fy, name=name)
    run_validation(session, invoice)
    invoice.status = status
    session.commit()
    return invoice


@pytest.fixture
def books(session):
    client = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
    session.add(client)
    session.flush()
    fy = FinancialYear(client_id=client.id, label="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
    session.add(fy)
    session.flush()
    approved(session, client, fy, "a.pdf", invoice_number="A/1", invoice_date=date(2026, 6, 10))
    approved(session, client, fy, "b.pdf", invoice_number="B/2", invoice_date=date(2026, 7, 5))
    approved(session, client, fy, "c.pdf", invoice_number="C/3", invoice_date=date(2026, 7, 20),
             supplier_name="=HYPERLINK(evil)")
    approved(session, client, fy, "d.pdf", status=InvoiceStatus.READY, invoice_number="D/4")
    approved(session, client, fy, "e.pdf", status=InvoiceStatus.REJECTED, invoice_number="E/5")
    return client


def test_only_approved_invoices_are_exported(session, books):
    assert [i.invoice_number for i in exports.approved_invoices(session, books)] == ["A/1", "B/2", "C/3"]


def test_month_filter_and_the_months_on_offer(session, books):
    july = exports.approved_invoices(session, books, exports.parse_month("2026-07"))
    assert [i.invoice_number for i in july] == ["B/2", "C/3"]
    assert exports.available_months(session, books) == ["2026-07", "2026-06"]
    assert exports.parse_month("2026-13") is None and exports.parse_month("july") is None


def test_december_month_ends_at_january(session, books):
    assert exports.approved_invoices(session, books, (2026, 12)) == []


def test_csv_has_rupee_columns_and_defuses_formulas(session, books):
    text = exports.invoices_csv(exports.approved_invoices(session, books))
    lines = text.lstrip("﻿").splitlines()
    assert lines[0].startswith("Invoice date,Invoice number,Supplier")
    first = lines[1].split(",")
    assert first[:2] == ["2026-06-10", "A/1"]
    assert "1000.00" in first and "90.00" in first and "1180.00" in first
    assert "'=HYPERLINK(evil)" in text and ",=HYPERLINK" not in text


def test_register_has_month_subtotals_and_a_grand_total(session, books):
    months, grand = exports.build_register(exports.approved_invoices(session, books))
    assert [m.key for m in months] == ["2026-06", "2026-07"]
    assert months[1].totals.count == 2 and months[1].totals.taxable == 200000
    assert grand.count == 3 and grand.cgst == 27000 and grand.gst == 54000 and grand.total == 354000
    text = exports.register_csv(books, exports.approved_invoices(session, books))
    assert "Total July 2026" in text and "Grand total" in text


def vouchers(session, books):
    root = ET.fromstring(exports.tally_xml(books, exports.approved_invoices(session, books)))
    return root, root.findall(".//VOUCHER")


def test_tally_xml_is_one_document_with_a_balanced_voucher_per_invoice(session, books):
    root, found = vouchers(session, books)
    assert root.tag == "ENVELOPE" and len(found) == 3
    first = found[0]
    assert first.get("VCHTYPE") == "Purchase"
    assert first.findtext("DATE") == "20260610" and first.findtext("VOUCHERNUMBER") == "A/1"
    entries = {e.findtext("LEDGERNAME"): e for e in first.findall("ALLLEDGERENTRIES.LIST")}
    assert entries["Sahyadri Steel"].findtext("AMOUNT") == "1180.00"
    assert entries["Sahyadri Steel"].findtext("ISDEEMEDPOSITIVE") == "No"
    assert entries["Purchase"].findtext("AMOUNT") == "-1000.00"
    assert entries["Input CGST"].findtext("AMOUNT") == "-90.00" and entries["Input SGST"].findtext("AMOUNT") == "-90.00"
    for voucher in found:
        assert sum(float(e.findtext("AMOUNT")) for e in voucher.findall("ALLLEDGERENTRIES.LIST")) == pytest.approx(0)


def test_a_difference_between_total_and_parts_is_booked_to_round_off(session, books):
    approved(session, books, session.scalar(select(FinancialYear)), "f.pdf", invoice_number="F/6",
             invoice_date=date(2026, 8, 1), total_paise=118040, round_off_paise=40)
    _, found = vouchers(session, books)
    odd = next(v for v in found if v.findtext("VOUCHERNUMBER") == "F/6")
    amounts = {e.findtext("LEDGERNAME"): e.findtext("AMOUNT") for e in odd.findall("ALLLEDGERENTRIES.LIST")}
    assert amounts["Round Off"] == "-0.40"
    assert sum(float(a) for a in amounts.values()) == pytest.approx(0)


def test_tally_xml_declares_the_ledgers_the_vouchers_use(session, books):
    root, _ = vouchers(session, books)
    names = {x.get("NAME") for x in root.iter("LEDGER")}
    assert {"Purchase", "Input CGST", "Input SGST", "Input IGST", "Round Off", "Sahyadri Steel"} <= names


def test_igst_invoice_uses_the_igst_ledger(session):
    client = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
    session.add(client)
    session.flush()
    fy = FinancialYear(client_id=client.id, label="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
    session.add(fy)
    session.flush()
    invoice = add_invoice(session, client, inter_state(), fy)
    run_validation(session, invoice)
    invoice.status = InvoiceStatus.APPROVED
    session.commit()
    root = ET.fromstring(exports.tally_xml(client, [invoice]))
    ledgers = [e.findtext("LEDGERNAME") for e in root.find(".//VOUCHER").findall("ALLLEDGERENTRIES.LIST")]
    assert "Input IGST" in ledgers and "Input CGST" not in ledgers


@pytest.fixture
def web(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'app.db'}", upload_dir=tmp_path / "uploads",
                        sarvam_api_key="", extractor="local", ocr_engine="tesseract", _env_file=None)
    app = create_app(settings)
    with TestClient(app) as client:
        with app.state.sessions() as s:
            make_user(s)
        sign_in(client)
        yield client, app


def seeded(app):
    with app.state.sessions() as s:
        client = Client(name="Kaveri Hardware", gstin=BUYER_29, state_code="29")
        s.add(client)
        s.flush()
        fy = FinancialYear(client_id=client.id, label="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
        s.add(fy)
        s.flush()
        a = approved(s, client, fy, "a.pdf", invoice_number="A/1", invoice_date=date(2026, 6, 10))
        q = approved(s, client, fy, "q.pdf", status=InvoiceStatus.NEEDS_REVIEW, invoice_number="Q/9", total_paise=999)
        return client.id, a.id, q.id


def test_download_routes_and_their_audit_entries(web):
    client, app = web
    client_id, _, _ = seeded(app)
    csv = client.get(f"/clients/{client_id}/export/invoices.csv")
    assert csv.status_code == 200 and "attachment" in csv.headers["content-disposition"]
    assert "A/1" in csv.text and "Q/9" not in csv.text
    tally = client.get(f"/clients/{client_id}/export/tally.xml?month=2026-06")
    assert tally.headers["content-type"].startswith("application/xml") and b"<VOUCHER " in tally.content
    assert "A/1" in client.get(f"/clients/{client_id}/export/register.csv").text
    assert client.get(f"/clients/{client_id}/export/invoices.csv?month=junk").status_code == 400
    assert client.get("/clients/999/export/invoices.csv").status_code == 404
    with app.state.sessions() as s:
        actions = [a.new_value for a in s.scalars(select(AuditLog).where(AuditLog.action == "export"))]
    assert actions == ["invoices: 1 invoices", "tally 2026-06: 1 invoices", "register: 1 invoices"]


def test_register_and_dashboard_pages(web):
    client, app = web
    client_id, _, _ = seeded(app)
    page = client.get(f"/clients/{client_id}/register")
    assert page.status_code == 200 and "June 2026" in page.text and "A/1" in page.text and "Q/9" not in page.text
    assert "No approved invoices in 2026-01" in client.get(f"/clients/{client_id}/register?month=2026-01").text
    dash = client.get("/dashboard")
    assert dash.status_code == 200 and "Kaveri Hardware" in dash.text and "Checks that fail most" in dash.text


def test_review_flow_through_the_pages(web):
    client, app = web
    _, approved_id, query_id = seeded(app)
    page = client.get(f"/invoices/{query_id}")
    assert 'name="total"' in page.text and "Approve anyway" in page.text and "Grand total" in page.text

    refused = client.post(f"/invoices/{query_id}/approve", follow_redirects=True)
    assert "still failing" in refused.text
    saved = client.post(f"/invoices/{query_id}/edit", data={"has_form": "1", "total": "1180.00"}, follow_redirects=True)
    assert "Saved and checked again" in saved.text and "1,180.00" in saved.text
    assert "approved" in client.post(f"/invoices/{query_id}/approve", follow_redirects=True).text.lower()
    assert 'name="total"' not in client.get(f"/invoices/{query_id}").text
    assert "Reopened" in client.post(f"/invoices/{query_id}/reopen", follow_redirects=True).text
    assert "Rejected" in client.post(f"/invoices/{query_id}/reject", data={"reason": "dup"}, follow_redirects=True).text
    assert "Reopen the invoice before editing" in client.post(
        f"/invoices/{query_id}/edit", data={"total": "1"}, follow_redirects=True).text
    assert client.post("/invoices/999/approve").status_code == 404
