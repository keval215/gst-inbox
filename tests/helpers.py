"""Builders for invoices used by the validation tests."""

from datetime import date

from app.models import Client, Document, FinancialYear, Invoice, LineItem
from app.services.gstin import make_gstin

SUPPLIER_27 = make_gstin("27", "ABCDE1234F")
SUPPLIER_29 = make_gstin("29", "LMNOP4321Q")
BUYER_29 = make_gstin("29", "PQRSX5678K")
OTHER_29 = make_gstin("29", "ZZZZZ9999Z")
TODAY = date(2026, 12, 9)


def make_client(gstin: str = BUYER_29) -> Client:
    return Client(id=1, name="Kaveri Hardware", gstin=gstin, state_code=gstin[:2])


def line(no=1, description="Steel rod", qty=10, price=10000, amount=100000, rate=1800) -> LineItem:
    return LineItem(client_id=1, line_no=no, description=description, quantity=qty, unit_price_paise=price,
                    taxable_paise=amount, gst_rate_bp=rate)


def inter_state(**changes) -> Invoice:
    """Supplier in Maharashtra, buyer in Karnataka: IGST 18% on Rs 1,000."""
    fields = dict(
        client_id=1, document_id=1, supplier_name="Sahyadri Steel", supplier_gstin=SUPPLIER_27,
        buyer_name="Kaveri Hardware", buyer_gstin=BUYER_29, invoice_number="SS/26-27/0001",
        invoice_date=date(2026, 7, 1), place_of_supply="29", taxable_paise=100000, igst_paise=18000,
        round_off_paise=0, total_paise=118000, line_items=[line()],
    )
    fields.update(changes)
    return Invoice(**fields)


def intra_state(**changes) -> Invoice:
    """Supplier and buyer both in Karnataka: CGST 9% + SGST 9% on Rs 1,000."""
    fields = dict(supplier_gstin=SUPPLIER_29, igst_paise=None, cgst_paise=9000, sgst_paise=9000)
    fields.update(changes)
    return inter_state(**fields)


def earlier(invoice_id: int, filename: str = "earlier.pdf") -> Invoice:
    other = inter_state(id=invoice_id)
    other.document = Document(original_filename=filename)
    return other


def add_invoice(session, client: Client, invoice: Invoice, fy: FinancialYear, name: str = "x.pdf") -> Invoice:
    """Store an invoice with its document, the way ingest does."""
    document = Document(client_id=client.id, original_filename=name, stored_path=name, sha256=f"{name}{id(invoice)}",
                        mime_type="application/pdf", size_bytes=1)
    session.add(document)
    session.flush()
    invoice.client_id, invoice.document_id, invoice.financial_year_id = client.id, document.id, fy.id
    for item in invoice.line_items:
        item.client_id = client.id
    session.add(invoice)
    session.flush()
    return invoice
