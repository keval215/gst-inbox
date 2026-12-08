from datetime import date

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.db import init_db, make_engine, make_session_factory
from app.models import Client, Document, FinancialYear, Invoice, LineItem
from app.money import format_inr, to_paise


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


def test_all_tables_are_created(session):
    tables = set(inspect(session.get_bind()).get_table_names())
    assert {
        "users", "clients", "user_clients", "financial_years", "documents",
        "invoices", "line_items", "validation_results", "audit_log",
    } <= tables


def test_wal_mode_is_on(session):
    mode = session.connection().exec_driver_sql("PRAGMA journal_mode").scalar()
    assert mode == "wal"


def test_insert_client_and_invoice(session):
    client = Client(name="Shah Traders", gstin="27AAPFU0939F1ZV", state_code="27")
    session.add(client)
    session.flush()
    fy = FinancialYear(client_id=client.id, label="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
    doc = Document(
        client_id=client.id, original_filename="inv.pdf", stored_path="x/inv.pdf",
        sha256="0" * 64, mime_type="application/pdf", size_bytes=1234,
    )
    session.add_all([fy, doc])
    session.flush()
    invoice = Invoice(
        client_id=client.id, document_id=doc.id, financial_year_id=fy.id,
        invoice_number="INV-001", invoice_date=date(2026, 5, 2),
        taxable_paise=to_paise("10,000.00"), cgst_paise=to_paise(900), sgst_paise=to_paise(900),
        total_paise=to_paise(11800),
    )
    invoice.line_items.append(
        LineItem(client_id=client.id, line_no=1, description="Steel rod", quantity=10,
                 unit_price_paise=100000, taxable_paise=1000000, gst_rate_bp=1800)
    )
    session.add(invoice)
    session.commit()

    saved = session.scalars(select(Invoice)).one()
    assert saved.total_paise == 1180000
    assert saved.line_items[0].gst_rate_bp == 1800
    assert saved.document.original_filename == "inv.pdf"


def test_same_file_cannot_be_stored_twice_for_one_client(session):
    client = Client(name="A", gstin="27AAPFU0939F1ZV", state_code="27")
    session.add(client)
    session.flush()
    for _ in range(2):
        session.add(Document(client_id=client.id, original_filename="a.pdf", stored_path="a",
                             sha256="f" * 64, mime_type="application/pdf", size_bytes=1))
    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize(
    "raw, paise",
    [("1,23,456.70", 12345670), ("₹ 99.995", 10000), (0.1, 10), ("", None), (None, None)],
)
def test_to_paise(raw, paise):
    assert to_paise(raw) == paise


def test_format_inr_uses_indian_grouping():
    assert format_inr(123456789) == "12,34,567.89"
    assert format_inr(99900) == "999.00"
    assert format_inr(-150) == "-1.50"
