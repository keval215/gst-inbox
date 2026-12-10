"""Exports of approved invoices: CSV, Tally XML vouchers and the monthly purchase register."""

import csv
import io
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Client, Invoice, InvoiceStatus
from app.money import to_rupees
from app.services.gstin import STATE_CODES

TAX_LEDGERS = {"cgst": "Input CGST", "sgst": "Input SGST", "igst": "Input IGST", "cess": "Input Cess"}
PURCHASE_LEDGER = "Purchase"
ROUND_OFF_LEDGER = "Round Off"
CREDITOR_GROUP = "Sundry Creditors"


def parse_month(value: str | None) -> tuple[int, int] | None:
    """'2026-04' -> (2026, 4); anything else -> None."""
    try:
        year, month = (int(part) for part in (value or "").split("-"))
        return (year, month) if 2000 <= year <= 2100 and 1 <= month <= 12 else None
    except ValueError:
        return None


def approved_invoices(session: Session, client: Client, month: tuple[int, int] | None = None) -> list[Invoice]:
    """The client's approved invoices, oldest first, optionally for one calendar month."""
    query = (select(Invoice).where(Invoice.client_id == client.id, Invoice.status == InvoiceStatus.APPROVED)
             .options(selectinload(Invoice.line_items), selectinload(Invoice.document))
             .order_by(Invoice.invoice_date, Invoice.id))
    if month:
        first = date(month[0], month[1], 1)
        after = date(month[0] + (month[1] == 12), month[1] % 12 + 1, 1)
        query = query.where(Invoice.invoice_date >= first, Invoice.invoice_date < after)
    return list(session.scalars(query))


def available_months(session: Session, client: Client) -> list[str]:
    """Months (YYYY-MM) that have approved invoices, newest first."""
    dates = session.scalars(select(Invoice.invoice_date).where(
        Invoice.client_id == client.id, Invoice.status == InvoiceStatus.APPROVED,
        Invoice.invoice_date.is_not(None)).distinct())
    return sorted({f"{d.year}-{d.month:02d}" for d in dates}, reverse=True)


def _rupees(paise: int | None) -> str:
    value = to_rupees(paise)
    return "" if value is None else f"{value:.2f}"


def _safe(text: str | None) -> str:
    """Stop a spreadsheet from running a supplier name or number that starts like a formula."""
    text = text or ""
    return "'" + text if text[:1] in "=+-@\t\r" else text


def _gst_total(inv: Invoice) -> int:
    return sum(p or 0 for p in (inv.cgst_paise, inv.sgst_paise, inv.igst_paise, inv.cess_paise))


def _csv(rows: list[list[str]]) -> str:
    buffer = io.StringIO(newline="")
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)
    return "﻿" + buffer.getvalue()  # the byte-order mark makes Excel read ₹ and Indian names correctly


INVOICE_COLUMNS = ["Invoice date", "Invoice number", "Supplier", "Supplier GSTIN", "Place of supply",
                   "Reverse charge", "Taxable value", "CGST", "SGST", "IGST", "Cess", "Round off", "Total",
                   "Source file"]


def _invoice_row(inv: Invoice) -> list[str]:
    pos = f"{inv.place_of_supply}-{STATE_CODES.get(inv.place_of_supply, '')}" if inv.place_of_supply else ""
    return [inv.invoice_date.isoformat() if inv.invoice_date else "", _safe(inv.invoice_number),
            _safe(inv.supplier_name), inv.supplier_gstin or "", pos, "Yes" if inv.reverse_charge else "No",
            _rupees(inv.taxable_paise), _rupees(inv.cgst_paise), _rupees(inv.sgst_paise), _rupees(inv.igst_paise),
            _rupees(inv.cess_paise), _rupees(inv.round_off_paise), _rupees(inv.total_paise),
            _safe(inv.document.original_filename if inv.document else "")]


def invoices_csv(invoices: list[Invoice]) -> str:
    return _csv([INVOICE_COLUMNS] + [_invoice_row(inv) for inv in invoices])


@dataclass
class Totals:
    count: int = 0
    taxable: int = 0
    cgst: int = 0
    sgst: int = 0
    igst: int = 0
    cess: int = 0
    total: int = 0

    def add(self, inv: Invoice) -> None:
        self.count += 1
        self.taxable += inv.taxable_paise or 0
        self.cgst += inv.cgst_paise or 0
        self.sgst += inv.sgst_paise or 0
        self.igst += inv.igst_paise or 0
        self.cess += inv.cess_paise or 0
        self.total += inv.total_paise or 0

    @property
    def gst(self) -> int:
        return self.cgst + self.sgst + self.igst + self.cess


@dataclass
class RegisterMonth:
    label: str  # "April 2026"
    key: str  # "2026-04"
    invoices: list[Invoice] = field(default_factory=list)
    totals: Totals = field(default_factory=Totals)


def build_register(invoices: list[Invoice]) -> tuple[list[RegisterMonth], Totals]:
    """Group invoices by calendar month with a subtotal for each month and a grand total."""
    months: dict[str, RegisterMonth] = {}
    grand = Totals()
    for inv in invoices:
        key = f"{inv.invoice_date.year}-{inv.invoice_date.month:02d}" if inv.invoice_date else "undated"
        label = inv.invoice_date.strftime("%B %Y") if inv.invoice_date else "No invoice date"
        month = months.setdefault(key, RegisterMonth(label, key))
        month.invoices.append(inv)
        month.totals.add(inv)
        grand.add(inv)
    return [months[k] for k in sorted(months)], grand


def _totals_row(label: str, t: Totals) -> list[str]:
    return [label, "", f"{t.count} invoices", "", "", "", _rupees(t.taxable), _rupees(t.cgst), _rupees(t.sgst),
            _rupees(t.igst), _rupees(t.cess), "", _rupees(t.total), ""]


def register_csv(client: Client, invoices: list[Invoice]) -> str:
    months, grand = build_register(invoices)
    rows = [[_safe(f"Purchase register: {client.name} ({client.gstin})")], INVOICE_COLUMNS]
    for month in months:
        rows.extend(_invoice_row(inv) for inv in month.invoices)
        rows.append(_totals_row(f"Total {month.label}", month.totals))
    rows.append(_totals_row("Grand total", grand))
    return _csv(rows)


def _voucher_ledger(parent: ET.Element, name: str, paise: int, debit: bool) -> None:
    """One ledger line. Tally writes debits as negative amounts with ISDEEMEDPOSITIVE Yes."""
    entry = ET.SubElement(parent, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(entry, "LEDGERNAME").text = name
    ET.SubElement(entry, "ISDEEMEDPOSITIVE").text = "Yes" if debit else "No"
    amount = Decimal(paise) / 100
    ET.SubElement(entry, "AMOUNT").text = f"{(-amount if debit else amount):.2f}"


def _ledger_master(message: ET.Element, name: str, parent: str, gstin: str | None = None, state: str | None = None) -> None:
    ledger = ET.SubElement(ET.SubElement(message, "TALLYMESSAGE", {"xmlns:UDF": "TallyUDF"}), "LEDGER",
                           {"NAME": name, "ACTION": "Create"})
    ET.SubElement(ledger, "NAME").text = name
    ET.SubElement(ledger, "PARENT").text = parent
    if gstin:
        ET.SubElement(ledger, "PARTYGSTIN").text = gstin
        ET.SubElement(ledger, "GSTREGISTRATIONTYPE").text = "Regular"
    if state:
        ET.SubElement(ledger, "LEDSTATENAME").text = state


def tally_xml(client: Client, invoices: list[Invoice]) -> bytes:
    """Tally import file: the ledgers the vouchers use, then one Purchase voucher per invoice."""
    envelope = ET.Element("ENVELOPE")
    ET.SubElement(ET.SubElement(envelope, "HEADER"), "TALLYREQUEST").text = "Import Data"
    importdata = ET.SubElement(ET.SubElement(envelope, "BODY"), "IMPORTDATA")
    request = ET.SubElement(importdata, "REQUESTDESC")
    ET.SubElement(request, "REPORTNAME").text = "Vouchers"
    ET.SubElement(ET.SubElement(request, "STATICVARIABLES"), "SVCURRENTCOMPANY").text = client.name
    data = ET.SubElement(importdata, "REQUESTDATA")

    _ledger_master(data, PURCHASE_LEDGER, "Purchase Accounts")
    _ledger_master(data, ROUND_OFF_LEDGER, "Indirect Expenses")
    for name in TAX_LEDGERS.values():
        _ledger_master(data, name, "Duties & Taxes")
    seen: set[str] = set()
    for inv in invoices:
        party = inv.supplier_name or inv.supplier_gstin or "Unknown supplier"
        if party not in seen:
            seen.add(party)
            _ledger_master(data, party, CREDITOR_GROUP, inv.supplier_gstin,
                           STATE_CODES.get(inv.supplier_gstin[:2]) if inv.supplier_gstin else None)

    for inv in invoices:
        message = ET.SubElement(data, "TALLYMESSAGE", {"xmlns:UDF": "TallyUDF"})
        voucher = ET.SubElement(message, "VOUCHER", {"VCHTYPE": "Purchase", "ACTION": "Create",
                                                     "OBJVIEW": "Accounting Voucher View"})
        day = inv.invoice_date.strftime("%Y%m%d") if inv.invoice_date else ""
        party = inv.supplier_name or inv.supplier_gstin or "Unknown supplier"
        ET.SubElement(voucher, "DATE").text = day
        ET.SubElement(voucher, "VOUCHERTYPENAME").text = "Purchase"
        ET.SubElement(voucher, "VOUCHERNUMBER").text = inv.invoice_number or f"INV-{inv.id}"
        ET.SubElement(voucher, "REFERENCE").text = inv.invoice_number or ""
        ET.SubElement(voucher, "REFERENCEDATE").text = day
        ET.SubElement(voucher, "EFFECTIVEDATE").text = day
        ET.SubElement(voucher, "PARTYLEDGERNAME").text = party
        ET.SubElement(voucher, "PARTYGSTIN").text = inv.supplier_gstin or ""
        ET.SubElement(voucher, "PLACEOFSUPPLY").text = STATE_CODES.get(inv.place_of_supply or "", "")
        ET.SubElement(voucher, "ISINVOICE").text = "Yes"
        if inv.reverse_charge:
            ET.SubElement(voucher, "NARRATION").text = "Reverse charge applies"

        total = inv.total_paise or 0
        _voucher_ledger(voucher, party, total, debit=False)
        booked = 0
        taxable = inv.taxable_paise or 0
        _voucher_ledger(voucher, PURCHASE_LEDGER, taxable, debit=True)
        booked += taxable
        for key, ledger in TAX_LEDGERS.items():
            paise = getattr(inv, f"{key}_paise") or 0
            if paise:
                _voucher_ledger(voucher, ledger, paise, debit=True)
                booked += paise
        residue = total - booked  # keeps the voucher balanced; normally the invoice's round off
        if residue:
            _voucher_ledger(voucher, ROUND_OFF_LEDGER, abs(residue), debit=residue > 0)

    ET.indent(envelope)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(envelope, encoding="utf-8")
