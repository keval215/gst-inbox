"""Sarvam mapping and job flow, checked offline with a stand-in for the HTTP calls."""

from types import SimpleNamespace

import pytest

from app.services import sarvam
from app.services.extraction import ExtractionError
from app.services.sarvam import SarvamExtractor, confidences, to_extracted

RESULT = {
    "supplier_name": "Malabar Electricals", "supplier_gstin": "32kgmfm5696l1z0 ", "buyer_gstin": "27XYYFD9609O1ZB",
    "invoice_number": "ME/26-27/0291", "invoice_date": "2026-11-03", "place_of_supply": "27",
    "taxable_value": 453940.85, "cgst": None, "sgst": None, "igst": "81,750.44", "round_off": -0.29,
    "total": 535691, "line_items": [
        {"description": "Office chair", "hsn_sac": 9401, "quantity": 100, "unit_price": 4535.3,
         "taxable_value": 453530, "gst_rate": 18},
        {"description": ""},  # empty rows are dropped
    ],
}


def test_result_maps_to_invoice_fields():
    inv = to_extracted(RESULT)
    assert inv.supplier_gstin == "32KGMFM5696L1Z0"
    assert inv.invoice_date.isoformat() == "2026-11-03"
    assert inv.igst == 81750.44 and inv.cgst is None
    assert len(inv.line_items) == 1 and inv.line_items[0].hsn_sac == "9401"


def test_single_digit_state_code_is_padded():
    assert to_extracted({"place_of_supply": "7"}).place_of_supply == "07"


def test_confidences_take_lowest_line_score():
    ann = {"total": {"confidence": 0.99}, "cgst": {"confidence": 0},
           "line_items": [{"description": {"confidence": 0.9}, "gst_rate": {"confidence": 0.6}}]}
    assert confidences(ann) == {"total": 0.99, "cgst": 0.0, "line_items": 0.6}


def _fake_http(monkeypatch, submit_status=200, final="completed"):
    calls = []

    def post(url, **kw):
        calls.append(("POST", url, kw))
        return SimpleNamespace(status_code=submit_status, text="", json=lambda: {"job_id": "j1"})

    def get(url, **kw):
        calls.append(("GET", url, kw))
        body = {"status": final} if url.endswith("/status") else {
            "result": RESULT, "annotations": {"total": {"confidence": 0.98}}}
        return SimpleNamespace(status_code=200, json=lambda: body, raise_for_status=lambda: None)

    monkeypatch.setattr(sarvam.requests, "post", post)
    monkeypatch.setattr(sarvam.requests, "get", get)
    return calls


def test_job_flow(monkeypatch):
    calls = _fake_http(monkeypatch)
    extraction, conf = SarvamExtractor("k").extract_document(b"%PDF", "a.pdf", "application/pdf")
    assert extraction.method == "sarvam:basic" and conf == {"total": 0.98}
    submit = calls[0][2]
    assert calls[0][1].endswith("/job/extract")
    assert submit["data"]["mode"] == "basic" and '"supplier_gstin"' in submit["data"]["schema"]


@pytest.mark.parametrize("status, text", [(401, "API key"), (402, "credits")])
def test_auth_and_credit_errors_are_explained(monkeypatch, status, text):
    _fake_http(monkeypatch, submit_status=status)
    with pytest.raises(ExtractionError, match=text):
        SarvamExtractor("k").extract_document(b"%PDF", "a.pdf", "application/pdf")


def test_failed_job_raises(monkeypatch):
    _fake_http(monkeypatch, final="failed")
    with pytest.raises(ExtractionError, match="failed"):
        SarvamExtractor("k").extract_document(b"%PDF", "a.pdf", "application/pdf")


