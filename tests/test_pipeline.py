"""Local first; Sarvam only when the local result is doubtful."""

from types import SimpleNamespace

import pytest

from app.services.extraction import ExtractedInvoice, ExtractedLine, Extraction
from app.services.gstin import make_gstin
from app.services.pipeline import Pipeline, build_pipeline
from app.services.selfcheck import doubts

GOOD = dict(
    supplier_gstin=make_gstin("27", "ABCDE1234F"), buyer_gstin=make_gstin("29", "PQRSX5678K"),
    invoice_number="A/1", invoice_date="2026-07-01", taxable_value=1000.0, igst=180.0, round_off=0.0,
    total=1180.0, line_items=[ExtractedLine(description="Steel", taxable_value=1000.0)],
)


def test_consistent_invoice_has_no_doubts():
    assert doubts(ExtractedInvoice(**GOOD)) == []


@pytest.mark.parametrize("change, reason", [
    ({"total": None}, "not read: total"),
    ({"supplier_gstin": GOOD["supplier_gstin"][:14] + "X"}, "supplier GSTIN fails"),
    ({"total": 1280.0}, "does not equal the total"),
    ({"igst": None, "cgst": 90.0, "sgst": 95.0, "total": 1185.0}, "CGST and SGST differ"),
    ({"line_items": []}, "no line items"),
    ({"line_items": [ExtractedLine(description="Steel", taxable_value=900.0)]}, "do not add up"),
])
def test_each_kind_of_doubt(change, reason):
    found = doubts(ExtractedInvoice(**{**GOOD, **change}))
    assert any(reason in d for d in found), found


class FakeText:
    method = "rules"

    def __init__(self, fields):
        self.fields = fields

    def extract(self, text):
        return Extraction(self.fields, self.method)


class FakeSarvam:
    def __init__(self, fail=False):
        self.calls, self.fail = 0, fail

    def extract_document(self, data, filename, mime):
        from app.services.extraction import ExtractionError
        self.calls += 1
        if self.fail:
            raise ExtractionError("down")
        return Extraction(ExtractedInvoice(**GOOD), "sarvam:basic"), {"total": 0.99}


PDF_TEXT = SimpleNamespace(text="text", source="pdf_text", page_count=1)


@pytest.fixture(autouse=True)
def fake_reader(monkeypatch):
    monkeypatch.setattr("app.services.pipeline.read_document", lambda data, mime, ocr: PDF_TEXT)


def test_good_local_result_costs_nothing():
    sarvam = FakeSarvam()
    out = Pipeline(ocr=None, text_extractor=FakeText(ExtractedInvoice(**GOOD)), sarvam=sarvam).run("a.pdf", b"", "application/pdf")
    assert out.extraction.method == "rules" and sarvam.calls == 0


def test_doubtful_local_result_goes_to_sarvam():
    sarvam = FakeSarvam()
    bad = ExtractedInvoice(**{**GOOD, "total": None})
    out = Pipeline(ocr=None, text_extractor=FakeText(bad), sarvam=sarvam).run("a.pdf", b"", "application/pdf")
    assert sarvam.calls == 1 and out.extraction.method == "sarvam:basic"
    assert out.doubts == ["not read: total"] and out.text == "text"


def test_sarvam_failure_keeps_local_result_with_doubts():
    bad = ExtractedInvoice(**{**GOOD, "total": None})
    out = Pipeline(ocr=None, text_extractor=FakeText(bad), sarvam=FakeSarvam(fail=True)).run("a.pdf", b"", "application/pdf")
    assert out.extraction.method == "rules" and out.doubts


def test_without_sarvam_key_nothing_is_paid():
    bad = ExtractedInvoice(**{**GOOD, "total": None})
    out = Pipeline(ocr=None, text_extractor=FakeText(bad)).run("a.pdf", b"", "application/pdf")
    assert out.extraction.method == "rules"


def _settings(**kw):
    base = dict(extractor="auto", sarvam_api_key="", sarvam_mode="basic", anthropic_api_key="", anthropic_model="m")
    return SimpleNamespace(**{**base, **kw})


def test_build_pipeline_modes():
    assert build_pipeline(_settings(), None).sarvam is None
    assert build_pipeline(_settings(sarvam_api_key="k"), None).sarvam is not None
    assert build_pipeline(_settings(sarvam_api_key="k", extractor="local"), None).sarvam is None
    assert build_pipeline(_settings(sarvam_api_key="k", extractor="sarvam"), None).sarvam_first
    with pytest.raises(ValueError):
        build_pipeline(_settings(extractor="sarvam"), None)
    with pytest.raises(ValueError):
        build_pipeline(_settings(extractor="nonsense"), None)
