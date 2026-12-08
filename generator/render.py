"""Draw a PrintedInvoice as a PDF in one of three layouts, and make photo-like images."""

import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageEnhance, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.money import format_inr
from app.services.gstin import STATE_CODES
from generator.invoices import PrintedInvoice

W, H = A4
LAYOUTS = ("classic", "boxed", "compact")


def _rate(bp: int) -> str:
    return f"{bp / 100:g}%"


def _pos(inv: PrintedInvoice) -> str:
    return f"{inv.place_of_supply} - {STATE_CODES[inv.place_of_supply]}"


def _tax_rows(inv: PrintedInvoice) -> list[tuple[str, int]]:
    rows = [("Taxable Value", inv.taxable_paise)]
    if inv.cgst_paise or inv.sgst_paise:
        rows += [("CGST", inv.cgst_paise), ("SGST", inv.sgst_paise)]
    if inv.igst_paise:
        rows.append(("IGST", inv.igst_paise))
    rows.append(("Round Off", inv.round_off_paise))
    return rows


def _draw_lines_table(c: Canvas, inv: PrintedInvoice, top: float, cols: list[tuple[str, float]], size: int) -> float:
    """Draw the item table."""
    c.setFont("Helvetica-Bold", size)
    for header, x in cols:
        c.drawString(x, top, header)
    c.line(cols[0][1], top - 4, W - 40, top - 4)
    y = top - 16
    c.setFont("Helvetica", size)
    for n, line in enumerate(inv.lines, start=1):
        values = [
            str(n), line.description[:38], line.hsn_sac, str(line.quantity),
            format_inr(line.unit_price_paise), _rate(line.gst_rate_bp), format_inr(line.taxable_paise),
        ]
        for value, (_, x) in zip(values, cols):
            c.drawString(x, y, value)
        y -= 14
    c.line(cols[0][1], y + 6, W - 40, y + 6)
    return y - 10


def _draw_classic(c: Canvas, inv: PrintedInvoice) -> None:
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(W / 2, H - 50, "TAX INVOICE")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, H - 85, inv.supplier.name)
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 99, inv.supplier.address)
    c.drawString(40, H - 112, f"GSTIN: {inv.supplier_gstin_printed}")
    c.drawString(40, H - 125, f"State: {inv.supplier.state_name} (Code {inv.supplier.state_code})")

    c.drawString(360, H - 85, f"Invoice No.: {inv.invoice_number}")
    c.drawString(360, H - 99, f"Invoice Date: {inv.invoice_date:%d/%m/%Y}")
    c.drawString(360, H - 112, f"Place of Supply: {_pos(inv)}")
    c.drawString(360, H - 125, "Reverse Charge: No")

    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, H - 155, "Bill To:")
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 169, inv.buyer.name)
    c.drawString(40, H - 182, inv.buyer.address)
    c.drawString(40, H - 195, f"GSTIN: {inv.buyer.gstin}")

    cols = [("#", 40), ("Description", 60), ("HSN/SAC", 255), ("Qty", 310), ("Rate", 345), ("GST", 420), ("Amount", 470)]
    y = _draw_lines_table(c, inv, H - 230, cols, 9)

    c.setFont("Helvetica", 9)
    for label, value in _tax_rows(inv):
        c.drawString(360, y, label)
        c.drawRightString(W - 40, y, format_inr(value))
        y -= 14
    c.setFont("Helvetica-Bold", 11)
    c.drawString(360, y - 4, "Grand Total")
    c.drawRightString(W - 40, y - 4, f"Rs. {format_inr(inv.total_paise)}")

    c.setFont("Helvetica", 8)
    c.drawString(40, 80, "This is a computer generated invoice.")
    c.drawString(400, 60, f"For {inv.supplier.name}")
    c.drawString(400, 40, "Authorised Signatory")


def _draw_boxed(c: Canvas, inv: PrintedInvoice) -> None:
    c.setFillColor(colors.HexColor("#1f3b5c"))
    c.rect(0, H - 70, W, 70, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(40, H - 35, inv.supplier.name)
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 52, f"{inv.supplier.address}  |  GSTIN {inv.supplier_gstin_printed}")
    c.setFillColor(colors.black)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, H - 100, "Tax Invoice")
    c.setStrokeColor(colors.grey)
    c.rect(40, H - 185, 250, 70)
    c.rect(305, H - 185, 250, 70)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(48, H - 130, "Billed To")
    c.drawString(313, H - 130, "Invoice Details")
    c.setFont("Helvetica", 9)
    c.drawString(48, H - 144, inv.buyer.name)
    c.drawString(48, H - 157, inv.buyer.address[:48])
    c.drawString(48, H - 170, f"GSTIN/UIN: {inv.buyer.gstin}")
    c.drawString(313, H - 144, f"Invoice #: {inv.invoice_number}")
    c.drawString(313, H - 157, f"Dated: {inv.invoice_date:%d-%b-%Y}")
    c.drawString(313, H - 170, f"Place of Supply: {_pos(inv)}")

    cols = [("Sl", 40), ("Item", 60), ("HSN", 255), ("Qty", 305), ("Unit Price", 340), ("Tax", 415), ("Taxable Amt", 465)]
    y = _draw_lines_table(c, inv, H - 215, cols, 9)

    c.rect(330, y - 14 * len(_tax_rows(inv)) - 24, 225, 14 * len(_tax_rows(inv)) + 34)
    c.setFont("Helvetica", 9)
    for label, value in _tax_rows(inv):
        c.drawString(340, y, label)
        c.drawRightString(W - 48, y, format_inr(value))
        y -= 14
    c.setFont("Helvetica-Bold", 10)
    c.drawString(340, y - 4, "Total Amount Payable")
    c.drawRightString(W - 48, y - 4, format_inr(inv.total_paise))

    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, 60, "Goods once sold will not be taken back. Subject to local jurisdiction.")


def _draw_compact(c: Canvas, inv: PrintedInvoice) -> None:
    c.setFont("Courier-Bold", 13)
    c.drawString(40, H - 50, inv.supplier.name)
    c.setFont("Courier", 9)
    c.drawString(40, H - 64, inv.supplier.address)
    c.drawString(40, H - 77, f"GSTIN {inv.supplier_gstin_printed}")
    c.setFont("Courier-Bold", 11)
    c.drawString(40, H - 105, "GST INVOICE")
    c.setFont("Courier", 9)
    c.drawString(40, H - 120, f"Bill No: {inv.invoice_number}      Date: {inv.invoice_date:%Y-%m-%d}")
    c.drawString(40, H - 133, f"Customer: {inv.buyer.name}")
    c.drawString(40, H - 146, f"Customer GSTIN: {inv.buyer.gstin}")
    c.drawString(40, H - 159, f"Place of Supply: {_pos(inv)}")

    cols = [("No", 40), ("Particulars", 60), ("HSN", 265), ("Qty", 310), ("Rate", 345), ("GST%", 420), ("Value", 465)]
    c.setFont("Courier", 8)
    y = _draw_lines_table(c, inv, H - 190, cols, 8)

    c.setFont("Courier", 9)
    for label, value in _tax_rows(inv):
        c.drawString(330, y, f"{label:<15}{format_inr(value):>18}")
        y -= 13
    c.setFont("Courier-Bold", 10)
    c.drawString(330, y - 4, f"{'NET AMOUNT':<15}{format_inr(inv.total_paise):>16}")


_DRAWERS = {"classic": _draw_classic, "boxed": _draw_boxed, "compact": _draw_compact}


def render_pdf(inv: PrintedInvoice, layout: str) -> bytes:
    buffer = io.BytesIO()
    c = Canvas(buffer, pagesize=A4, invariant=1)  # invariant: same input, same bytes
    c.setTitle(f"Invoice {inv.invoice_number}")
    c.setAuthor(inv.supplier.name)
    _DRAWERS[layout](c, inv)
    c.showPage()
    c.save()
    return buffer.getvalue()


def photograph(pdf_bytes: bytes, rng: random.Random, dpi: int = 150) -> Image.Image:
    """Turn a PDF page into something like a phone photo or office scan."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        pix = doc[0].get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.85, 1.0))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.75, 1.0))
    tint = Image.new("RGB", img.size, (rng.randint(235, 250), rng.randint(228, 245), rng.randint(210, 235)))
    img = Image.blend(img, tint, 0.12)

    img = img.rotate(rng.uniform(-3.5, 3.5), resample=Image.BICUBIC, expand=True, fillcolor=(90, 90, 90))

    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.0)))
    noise = Image.effect_noise(img.size, rng.uniform(8, 20)).convert("RGB")
    img = Image.blend(img, noise, 0.06)
    return img


def save_jpeg(img: Image.Image, path: Path) -> None:
    img.save(path, "JPEG", quality=72, optimize=True)
