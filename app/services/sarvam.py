"""Field extraction with Sarvam Document AI (Extract API)."""

import json
import logging
import time
from datetime import date, datetime

import requests
from pydantic import ValidationError

from app.services.extraction import ExtractedInvoice, ExtractedLine, Extraction, ExtractionError

log = logging.getLogger(__name__)

BASE_URL = "https://api.sarvam.ai/doc-ai/v1"
TERMINAL = {"completed", "partially_completed", "failed", "rejected"}
POLL_SECONDS = 3
MAX_WAIT_SECONDS = 180

_AMOUNT = {"type": "number"}

SCHEMA = {
    "type": "object",
    "properties": {
        "supplier_name": {"type": "string", "description": "Name of the business that issued the invoice (the seller)"},
        "supplier_gstin": {"type": "string", "description": "Seller's 15-character GSTIN, exactly as printed, even if it looks wrong"},
        "buyer_name": {"type": "string", "description": "Name of the business the invoice is billed to"},
        "buyer_gstin": {"type": "string", "description": "Buyer's 15-character GSTIN, exactly as printed"},
        "invoice_number": {"type": "string", "description": "Invoice number or bill number"},
        "invoice_date": {"type": "string", "description": "Invoice date in YYYY-MM-DD format"},
        "place_of_supply": {"type": "string", "description": "Two-digit GST state code of the place of supply, for example 27 for Maharashtra"},
        "reverse_charge": {"type": "boolean", "description": "True only if the invoice says tax is payable on reverse charge"},
        "taxable_value": {**_AMOUNT, "description": "Total taxable value before GST, in rupees, as printed"},
        "cgst": {**_AMOUNT, "description": "Total CGST amount in rupees as printed; null if not on the invoice"},
        "sgst": {**_AMOUNT, "description": "Total SGST or UTGST amount in rupees as printed; null if not on the invoice"},
        "igst": {**_AMOUNT, "description": "Total IGST amount in rupees as printed; null if not on the invoice"},
        "cess": {**_AMOUNT, "description": "Total cess in rupees; null if not on the invoice"},
        "round_off": {**_AMOUNT, "description": "Round-off amount in rupees, negative if printed with a minus sign"},
        "total": {**_AMOUNT, "description": "Grand total payable in rupees, as printed"},
        "line_items": {
            "type": "array",
            "description": "Every item row of the invoice table, in order",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "Item or service description"},
                    "hsn_sac": {"type": "string", "description": "HSN or SAC code, digits only"},
                    "quantity": {"type": "number"},
                    "unit_price": {"type": "number", "description": "Rate per unit in rupees"},
                    "taxable_value": {"type": "number", "description": "Line amount before tax in rupees, as printed"},
                    "gst_rate": {"type": "number", "description": "GST rate in percent, for example 18"},
                },
            },
        },
    },
}


def _parse_date(value) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def _to_float(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


def to_extracted(result: dict) -> ExtractedInvoice:
    """Map Sarvam's flat result onto our schema, tolerating missing or odd values."""
    pos = result.get("place_of_supply")
    pos = str(pos).strip()[:2] if pos not in (None, "") else None
    if pos and pos.isdigit() and len(pos) == 1:
        pos = "0" + pos
    lines = []
    for row in result.get("line_items") or []:
        if not isinstance(row, dict) or not row.get("description"):
            continue
        lines.append(ExtractedLine(
            description=str(row["description"]),
            hsn_sac=str(row["hsn_sac"]).strip() if row.get("hsn_sac") not in (None, "") else None,
            quantity=_to_float(row.get("quantity")),
            unit_price=_to_float(row.get("unit_price")),
            taxable_value=_to_float(row.get("taxable_value")),
            gst_rate=_to_float(row.get("gst_rate")),
        ))
    try:
        return ExtractedInvoice(
            supplier_name=result.get("supplier_name") or None,
            supplier_gstin=(result.get("supplier_gstin") or "").replace(" ", "").upper() or None,
            buyer_name=result.get("buyer_name") or None,
            buyer_gstin=(result.get("buyer_gstin") or "").replace(" ", "").upper() or None,
            invoice_number=result.get("invoice_number") or None,
            invoice_date=_parse_date(result.get("invoice_date")),
            place_of_supply=pos,
            reverse_charge=bool(result.get("reverse_charge")),
            taxable_value=_to_float(result.get("taxable_value")),
            cgst=_to_float(result.get("cgst")),
            sgst=_to_float(result.get("sgst")),
            igst=_to_float(result.get("igst")),
            cess=_to_float(result.get("cess")),
            round_off=_to_float(result.get("round_off")),
            total=_to_float(result.get("total")),
            line_items=lines,
        )
    except ValidationError as exc:
        raise ExtractionError(f"Sarvam returned fields that do not fit the invoice schema: {exc}") from exc


def confidences(annotations: dict) -> dict[str, float]:
    """Top-level field -> confidence (0 to 1)."""
    out: dict[str, float] = {}
    for field, ann in (annotations or {}).items():
        if isinstance(ann, dict) and "confidence" in ann:
            out[field] = float(ann["confidence"])
        elif isinstance(ann, list):
            scores = [
                float(v["confidence"])
                for row in ann if isinstance(row, dict)
                for v in row.values() if isinstance(v, dict) and "confidence" in v
            ]
            if scores:
                out[field] = min(scores)
    return out


class SarvamExtractor:
    """Reads the document file directly; extract(text) is not used on this path."""

    reads_documents = True

    def __init__(self, api_key: str, mode: str = "basic") -> None:
        if mode not in {"basic", "advanced"}:
            raise ValueError("SARVAM_MODE must be basic or advanced")
        self.mode = mode
        self.method = f"sarvam:{mode}"
        self._headers = {"api-subscription-key": api_key}
        # No shared Session, so calls are safe from several threads.
        self._get = lambda url, **kw: requests.get(url, headers=self._headers, **kw)
        self._post = lambda url, **kw: requests.post(url, headers=self._headers, **kw)

    def extract_document(self, data: bytes, filename: str, mime: str) -> tuple[Extraction, dict[str, float]]:
        job_id = self._submit(data, filename, mime)
        status = self._wait(job_id)
        if status not in {"completed", "partially_completed"}:
            raise ExtractionError(f"Sarvam job {job_id} ended as {status}.")
        resp = self._get(f"{BASE_URL}/job/{job_id}/results", timeout=60)
        resp.raise_for_status()
        body = resp.json()
        fields = to_extracted(body.get("result") or {})
        log.info("Sarvam job %s for %s: %s", job_id, filename, status)
        return Extraction(fields, self.method), confidences(body.get("annotations") or {})

    def _submit(self, data: bytes, filename: str, mime: str) -> str:
        resp = self._post(
            f"{BASE_URL}/job/extract",
            files={"file": (filename, data, mime)},
            data={"schema": json.dumps(SCHEMA), "language": "en-IN", "output_format": "json", "mode": self.mode},
            timeout=120,
        )
        if resp.status_code == 402:
            raise ExtractionError("Sarvam credits are used up (HTTP 402). Add credits or set EXTRACTOR=rules.")
        if resp.status_code == 401:
            raise ExtractionError("Sarvam rejected the API key (HTTP 401). Check SARVAM_API_KEY in .env.")
        if resp.status_code >= 400:
            raise ExtractionError(f"Sarvam refused the document (HTTP {resp.status_code}): {resp.text[:300]}")
        return resp.json()["job_id"]

    def _wait(self, job_id: str) -> str:
        deadline = time.monotonic() + MAX_WAIT_SECONDS
        while time.monotonic() < deadline:
            resp = self._get(f"{BASE_URL}/job/{job_id}/status", timeout=30)
            resp.raise_for_status()
            status = resp.json().get("status", "")
            if status in TERMINAL:
                return status
            time.sleep(POLL_SECONDS)
        raise ExtractionError(f"Sarvam job {job_id} did not finish within {MAX_WAIT_SECONDS} seconds.")
