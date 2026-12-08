"""Turn invoice text into structured fields."""

import logging
import re
from datetime import date, datetime
from typing import NamedTuple, Protocol

from pydantic import BaseModel, Field

from app.services.gstin import STATE_CODES

log = logging.getLogger(__name__)


class ExtractedLine(BaseModel):
    description: str
    hsn_sac: str | None = Field(None, description="HSN or SAC code, digits only")
    quantity: float | None = None
    unit_price: float | None = Field(None, description="Rate per unit in rupees")
    taxable_value: float | None = Field(None, description="Line amount before tax, in rupees")
    gst_rate: float | None = Field(None, description="Total GST rate in percent, for example 18")


class ExtractedInvoice(BaseModel):
    supplier_name: str | None = None
    supplier_gstin: str | None = Field(None, description="15-character GSTIN of the seller, exactly as printed")
    buyer_name: str | None = None
    buyer_gstin: str | None = Field(None, description="15-character GSTIN of the buyer, exactly as printed")
    invoice_number: str | None = None
    invoice_date: date | None = None
    place_of_supply: str | None = Field(None, description="Two-digit GST state code of the place of supply")
    reverse_charge: bool = False
    taxable_value: float | None = Field(None, description="Total taxable value in rupees")
    cgst: float | None = None
    sgst: float | None = Field(None, description="SGST or UTGST amount in rupees")
    igst: float | None = None
    cess: float | None = None
    round_off: float | None = None
    total: float | None = Field(None, description="Grand total payable in rupees")
    line_items: list[ExtractedLine] = Field(default_factory=list)


class Extraction(NamedTuple):
    fields: ExtractedInvoice
    method: str  # "rules", "llm:<model>" or "rules (LLM failed)"


class Extractor(Protocol):
    def extract(self, text: str) -> Extraction: ...


_AMOUNT = r"(-?\s?[\d,]+\.\d{2})"
# Loose on purpose: a GSTIN misread by OCR (O as 0) is still captured, fails the checksum and gets re-read.
_GSTIN_LOOSE = re.compile(r"\b\d{2}(?=(?:[0-9]*[A-Z]){3})[A-Z0-9]{13}\b")
_BUYER_MARKERS = re.compile(r"\b(bill(?:ed)?\s+to|customer|buyer|recipient|consignee|ship(?:ped)?\s+to)\b", re.I)
_TITLE_LINE = re.compile(r"^\s*(tax\s+invoice|gst\s+invoice|invoice|bill\s+of\s+supply|original.*)\s*$", re.I)
_INVOICE_NO = re.compile(
    r"\b(?:invoice\s*(?:no\.?|number|#)|inv\.?\s*no\.?|bill\s*no\.?)\s*[:#.]?\s*([A-Z0-9][A-Z0-9/\-_.]{1,30})", re.I
)
_DATE = re.compile(
    r"\b(?:invoice\s+date|dated|date)\s*[:.]?\s*"
    r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{1,2}[\- ][A-Za-z]{3}[\- ]\d{4}|\d{4}-\d{2}-\d{2})",
    re.I,
)
_POS = re.compile(r"place\s+of\s+supply\s*[:.]?\s*(\d{2})?\s*[-–]?\s*([A-Za-z &]+)?", re.I)
_LINE_ROW = re.compile(
    r"^\s*(\d{1,3})\s*(\D.*?)\s+(\d{4,8})\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+(\d+(?:\.\d+)?)\s*%\s+([\d,]+\.\d{2})\s*$"
)
_TOTAL_LABELS = ["grand total", "total amount payable", "net amount", "invoice total", "total amount", "amount payable"]


_ROW_HEAD = re.compile(r"^\s*\d{1,3}\s*\D.*?\s+\d{4,8}\s*$")
_ROW_TAIL = re.compile(
    r"^\s*(?:\d{1,3}\s+)?(\d+(?:\.\d+)?\s+[\d,]+\.\d{2}\s+\d+(?:\.\d+)?\s*%\s+[\d,]+\.\d{2})\s*$"
)


def _join_split_rows(lines: list[str]) -> list[str]:
    """Rejoin table rows that OCR split across two lines."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        tail = _ROW_TAIL.match(lines[i + 1]) if i + 1 < len(lines) and _ROW_HEAD.match(line) else None
        if tail:
            out.append(f"{line.rstrip()}  {tail.group(1)}")
            i += 2
        else:
            out.append(line)
            i += 1
    return out


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    return float(raw.replace(",", "").replace(" ", ""))


def _labelled_amount(text: str, labels: list[str]) -> float | None:
    for label in labels:
        m = re.search(rf"(?im)^.*?\b{re.escape(label)}\b[^\d\n-]*{_AMOUNT}", text)
        if m:
            return _num(m.group(1))
    return None


def _parse_date(raw: str) -> date | None:
    raw = raw.strip().replace(".", "/")
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _state_code_from_name(name: str) -> str | None:
    name = name.strip().lower()
    for code, state in STATE_CODES.items():
        if state.lower() == name or (name and state.lower().startswith(name)):
            return code
    return None


def _first_column(line: str) -> str:
    return re.split(r"\s{2,}", line.strip())[0]


class RuleExtractor:
    method = "rules"

    def extract(self, text: str) -> Extraction:
        return Extraction(self.read_fields(text), self.method)

    def read_fields(self, text: str) -> ExtractedInvoice:
        lines = [l for l in text.splitlines() if l.strip()]
        out = ExtractedInvoice()

        # GSTINs: the supplier's comes before the buyer block, the buyer's after it.
        buyer_marker = _BUYER_MARKERS.search(text)
        cut = buyer_marker.start() if buyer_marker else len(text)
        gstins = [(m.start(), m.group(0)) for m in _GSTIN_LOOSE.finditer(text)]
        before = [g for pos, g in gstins if pos < cut]
        after = [g for pos, g in gstins if pos >= cut]
        out.supplier_gstin = before[0] if before else (gstins[0][1] if gstins else None)
        out.buyer_gstin = next((g for g in after if g != out.supplier_gstin), None)

        for line in lines:
            first = _first_column(line)
            if not _TITLE_LINE.match(first) and not _GSTIN_LOOSE.search(first):
                out.supplier_name = first.strip()
                break

        # Buyer name: after "Customer:" on the same line, or on the line after "Bill To".
        for i, line in enumerate(lines):
            m = _BUYER_MARKERS.search(line)
            if not m:
                continue
            rest = line[m.end():]
            # "Customer: Name" carries the name; "Bill To" alone or beside another column does not.
            same_column = not re.match(r"\s*:?\s*(\s{2,}|$)", rest)
            rest = _first_column(rest.lstrip(" :")) if same_column else ""
            if rest and not rest.upper().startswith("GSTIN"):
                out.buyer_name = rest
            elif i + 1 < len(lines):
                out.buyer_name = _first_column(lines[i + 1])
            break

        if m := _INVOICE_NO.search(text):
            out.invoice_number = m.group(1).rstrip(".")
        if m := _DATE.search(text):
            out.invoice_date = _parse_date(m.group(1))
        if m := _POS.search(text):
            code = m.group(1) or (_state_code_from_name(m.group(2)) if m.group(2) else None)
            out.place_of_supply = code
        out.reverse_charge = bool(re.search(r"reverse\s+charge\s*[:.]?\s*(yes|y)\b", text, re.I))

        out.taxable_value = _labelled_amount(text, ["taxable value", "taxable amount", "sub total", "subtotal"])
        out.cgst = _labelled_amount(text, ["cgst"])
        out.sgst = _labelled_amount(text, ["sgst", "utgst"])
        out.igst = _labelled_amount(text, ["igst"])
        out.cess = _labelled_amount(text, ["cess"])
        out.round_off = _labelled_amount(text, ["round off", "rounding off", "round-off"])
        out.total = _labelled_amount(text, _TOTAL_LABELS)

        for line in _join_split_rows(lines):
            if m := _LINE_ROW.match(line):
                out.line_items.append(
                    ExtractedLine(
                        description=m.group(2).strip(),
                        hsn_sac=m.group(3),
                        quantity=_num(m.group(4)),
                        unit_price=_num(m.group(5)),
                        gst_rate=_num(m.group(6)),
                        taxable_value=_num(m.group(7)),
                    )
                )
        return out


SYSTEM_PROMPT = """You read Indian GST purchase invoices and return their fields.

Report exactly what is printed, even when it looks wrong: a mistyped GSTIN, \
taxes that do not add up, or a wrong total must be copied as printed, because \
a later step checks them. Never compute a value that is not on the page; \
leave it empty instead.

Amounts are in rupees as plain numbers (1,23,456.70 becomes 123456.7). \
place_of_supply is the two-digit state code (Maharashtra is 27). The supplier \
is the business that issued the invoice; the buyer is the one it is billed to. \
The text may come from OCR and contain recognition errors; read it as a careful \
accountant would, but do not invent characters you cannot see."""


class LlmExtractor:
    def __init__(self, api_key: str, model: str) -> None:
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.method = f"llm:{model}"

    def extract(self, text: str) -> Extraction:
        response = self._client.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"<invoice_text>\n{text}\n</invoice_text>"}],
            output_format=ExtractedInvoice,
            output_config={"effort": "low"},
        )
        if response.stop_reason == "refusal":
            raise ExtractionError("The model declined to read this document.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise ExtractionError("The model's answer was cut off or did not match the schema.")
        return Extraction(response.parsed_output, self.method)


class ExtractionError(RuntimeError):
    pass


class FallbackExtractor:
    """Try Claude first; if the call fails, use the rules so the upload still goes through."""

    def __init__(self, primary: LlmExtractor, fallback: RuleExtractor) -> None:
        self.primary = primary
        self.fallback = fallback

    def extract(self, text: str) -> Extraction:
        try:
            return self.primary.extract(text)
        except (ExtractionError, self.primary._anthropic.APIError) as exc:
            log.warning("LLM extraction failed, using rules instead: %s", exc)
            return Extraction(self.fallback.read_fields(text), f"{self.fallback.method} (LLM failed)")


def build_extractor(api_key: str, model: str) -> Extractor:
    """Text-based extractor: Claude with rules as fallback, or rules alone."""
    if api_key:
        return FallbackExtractor(LlmExtractor(api_key, model), RuleExtractor())
    return RuleExtractor()

