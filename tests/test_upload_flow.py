"""End-to-end: generate a few invoices, upload them through the web app, check the stored fields."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AuditLog, Client, Invoice
from app.money import to_paise
from app.services.extraction import ExtractedInvoice, LlmExtractor, build_extractor
from generator.make_samples import generate


@pytest.fixture(scope="module")
def samples(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("samples")
    generate(out, count=12, seed=7)
    return out


@pytest.fixture
def app_client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'app.db'}", upload_dir=tmp_path / "uploads",
        anthropic_api_key="", sarvam_api_key="", extractor="local", ocr_engine="tesseract", _env_file=None,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app


def _add_client(app, record) -> int:
    with app.state.sessions() as s:
        existing = s.scalar(select(Client).where(Client.gstin == record["client_gstin"]))
        if existing:
            return existing.id
        c = Client(name=record["fields"]["buyer_name"], gstin=record["client_gstin"], state_code=record["client_gstin"][:2])
        s.add(c)
        s.commit()
        return c.id


def test_health(app_client):
    client, _ = app_client
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["extraction"].endswith("only")


def test_upload_pdf_shows_extracted_fields(app_client, samples):
    client, app = app_client
    record = next(json.loads(p.read_text()) for p in sorted((samples / "truth").glob("*.json"))
                  if json.loads(p.read_text())["format"] == "pdf")
    client_id = _add_client(app, record)
    pdf = (samples / record["file"]).read_bytes()

    resp = client.post(f"/clients/{client_id}/upload", files={"files": ("inv.pdf", pdf, "application/pdf")})
    assert resp.status_code == 200 and "/invoices/" in str(resp.url)
    page = resp.text
    assert record["fields"]["invoice_number"] in page
    assert record["fields"]["supplier_gstin"] in page

    with app.state.sessions() as s:
        inv = s.scalars(select(Invoice)).one()
        assert inv.total_paise == to_paise(record["fields"]["total"])
        assert inv.taxable_paise == to_paise(record["fields"]["taxable_value"])
        assert len(inv.line_items) == len(record["fields"]["line_items"])
        assert inv.financial_year_id is not None
        actions = [a.action for a in s.scalars(select(AuditLog)).all()]
        assert actions == ["upload", "extract"]


def test_same_file_twice_is_stored_once(app_client, samples):
    client, app = app_client
    record = json.loads(sorted((samples / "truth").glob("*.json"))[0].read_text())
    client_id = _add_client(app, record)
    data = (samples / record["file"]).read_bytes()
    for _ in range(2):
        client.post(f"/clients/{client_id}/upload", files={"files": ("a", data, "application/octet-stream")})
    with app.state.sessions() as s:
        assert len(s.scalars(select(Invoice)).all()) <= 1


def test_rejects_non_invoice_files(app_client, samples):
    client, app = app_client
    record = json.loads(sorted((samples / "truth").glob("*.json"))[0].read_text())
    client_id = _add_client(app, record)
    resp = client.post(f"/clients/{client_id}/upload", files={"files": ("notes.pdf", b"hello", "application/pdf")})
    assert "is not a PDF, JPEG, PNG, TIFF or WebP file" in resp.text


def test_rejects_oversized_files(tmp_path, samples):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", upload_dir=tmp_path / "u",
                        max_upload_mb=1, extractor="local", ocr_engine="tesseract", _env_file=None)
    app = create_app(settings)
    with TestClient(app) as client:
        record = json.loads(sorted((samples / "truth").glob("*.json"))[0].read_text())
        client_id = _add_client(app, record)
        big = b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10)
        resp = client.post(f"/clients/{client_id}/upload", files={"files": ("big.pdf", big, "application/pdf")})
        assert "the limit is 1 MB" in resp.text


def test_add_client_rejects_bad_gstin(app_client):
    client, _ = app_client
    resp = client.post("/clients", data={"name": "X", "gstin": "27AAPFU0939F1ZW"})
    assert "fails the checksum" in resp.text


def test_llm_extractor_uses_schema_and_handles_refusal():
    """The Claude call is checked with a stand-in client, so the test needs no API key or network."""
    fields = ExtractedInvoice(invoice_number="A/1", total=118.0)
    calls = []

    def fake_parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=fields)

    extractor = LlmExtractor.__new__(LlmExtractor)
    extractor.model, extractor.method = "claude-opus-5-5", "llm:claude-opus-5-5"
    extractor._client = SimpleNamespace(messages=SimpleNamespace(parse=fake_parse))
    result = extractor.extract("Invoice No: A/1  Grand Total 118.00")
    assert result.fields.invoice_number == "A/1"
    assert result.method == "llm:claude-opus-5-5"
    assert calls[0]["output_format"] is ExtractedInvoice
    assert calls[0]["model"] == "claude-opus-5-5"


def test_without_api_key_rules_are_used():
    assert build_extractor("", "claude-opus-5-5").extract("Invoice No: A/1").method == "rules"


def test_inbox_status_tabs_filter(app_client, samples):
    client, app = app_client
    record = json.loads(sorted((samples / "truth").glob("*.json"))[0].read_text())
    client_id = _add_client(app, record)
    client.post(f"/clients/{client_id}/upload",
                files={"files": ("a.pdf", (samples / record["file"]).read_bytes(), "application/pdf")})
    received = client.get(f"/?client_id={client_id}&status=needs_review").text
    approved = client.get(f"/?client_id={client_id}&status=approved").text
    assert record["fields"]["invoice_number"] in received
    assert "No invoices with this status" in approved
    assert "stamp received" in received


def test_unknown_status_falls_back_to_all(app_client):
    client, _ = app_client
    assert client.get("/?status=nonsense").status_code == 200


def test_ocr_engine_choice():
    from app.services.ocr import OcriaNanoEngine, TesseractEngine, build_ocr_engine
    assert isinstance(build_ocr_engine("tesseract"), TesseractEngine)
    assert isinstance(build_ocr_engine("ocria-nano"), OcriaNanoEngine)
    with pytest.raises(ValueError):
        build_ocr_engine("other")
