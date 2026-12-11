"""Accept an uploaded file: check it, store it, read it, extract fields, save the invoice."""

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Client, Document, DocumentStatus, FinancialYear, Invoice, LineItem
from app.money import to_paise
from app.services.extraction import ExtractedInvoice
from app.services.pipeline import Pipeline, ReadOutcome
from app.services.reader import IMAGE_MIMES, PDF_MIME, count_pages, problem_with, sniff_mime
from app.services.validation import run_validation

log = logging.getLogger(__name__)

ALLOWED_MIMES = {PDF_MIME} | IMAGE_MIMES
EXTENSIONS = {PDF_MIME: ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/tiff": ".tif", "image/webp": ".webp"}


class UploadRejected(ValueError):
    """A rejected upload; the message is shown to the user as is."""


@dataclass
class IngestResult:
    document: Document
    invoice: Invoice | None
    already_uploaded: bool = False


def financial_year_label(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def get_or_create_fy(session: Session, client_id: int, d: date) -> FinancialYear:
    label = financial_year_label(d)
    fy = session.scalar(select(FinancialYear).where(FinancialYear.client_id == client_id, FinancialYear.label == label))
    if fy is None:
        start = int(label[:4])
        fy = FinancialYear(client_id=client_id, label=label, start_date=date(start, 4, 1), end_date=date(start + 1, 3, 31))
        session.add(fy)
        session.flush()
    return fy


def _rate_bp(rate: float | None) -> int | None:
    return None if rate is None else round(rate * 100)


def build_invoice(client: Client, document: Document, fields: ExtractedInvoice, method: str) -> Invoice:
    invoice = Invoice(
        client_id=client.id,
        document_id=document.id,
        supplier_name=fields.supplier_name,
        supplier_gstin=fields.supplier_gstin.upper().replace(" ", "") if fields.supplier_gstin else None,
        buyer_name=fields.buyer_name,
        buyer_gstin=fields.buyer_gstin.upper().replace(" ", "") if fields.buyer_gstin else None,
        invoice_number=fields.invoice_number,
        invoice_date=fields.invoice_date,
        place_of_supply=fields.place_of_supply,
        reverse_charge=fields.reverse_charge,
        taxable_paise=to_paise(fields.taxable_value),
        cgst_paise=to_paise(fields.cgst),
        sgst_paise=to_paise(fields.sgst),
        igst_paise=to_paise(fields.igst),
        cess_paise=to_paise(fields.cess),
        round_off_paise=to_paise(fields.round_off),
        total_paise=to_paise(fields.total),
        extraction_method=method,
    )
    for n, line in enumerate(fields.line_items, start=1):
        invoice.line_items.append(
            LineItem(
                client_id=client.id,
                line_no=n,
                description=line.description[:300],
                hsn_sac=line.hsn_sac,
                quantity=line.quantity,
                unit_price_paise=to_paise(line.unit_price),
                taxable_paise=to_paise(line.taxable_value),
                gst_rate_bp=_rate_bp(line.gst_rate),
            )
        )
    return invoice


@dataclass
class Checked:
    """An upload that passed the checks and is not a repeat."""

    filename: str
    data: bytes
    mime: str
    sha: str


def check_upload(session: Session, client: Client, filename: str, data: bytes, max_bytes: int,
                 max_pages: int = 30, max_pixels: int = 60_000_000) -> Checked | Document:
    """Reject bad files; return the existing Document when the same file was uploaded before."""
    if not data:
        raise UploadRejected(f"{filename} is empty.")
    if len(data) > max_bytes:
        raise UploadRejected(f"{filename} is {len(data) / 1_048_576:.1f} MB; the limit is {max_bytes // 1_048_576} MB.")
    mime = sniff_mime(data)
    if mime not in ALLOWED_MIMES:
        raise UploadRejected(f"{filename} is not a PDF, JPEG, PNG, TIFF or WebP file.")
    if problem := problem_with(data, mime, max_pages, max_pixels):
        raise UploadRejected(f"{filename} {problem}.")
    sha = hashlib.sha256(data).hexdigest()
    existing = session.scalar(select(Document).where(Document.client_id == client.id, Document.sha256 == sha))
    return existing if existing is not None else Checked(filename, data, mime, sha)


def store(session: Session, client: Client, item: Checked, outcome: ReadOutcome, upload_dir: Path,
          user_id: int | None = None) -> IngestResult:
    folder = upload_dir / str(client.id)
    folder.mkdir(parents=True, exist_ok=True)
    # A short name keeps paths under the Windows 260-character limit.
    stored = folder / f"{item.sha[:16]}{EXTENSIONS[item.mime]}"
    try:
        stored.write_bytes(item.data)
    except OSError as exc:
        log.error("Could not save %s to %s: %s", item.filename, stored, exc)
        raise UploadRejected(f"{item.filename} could not be saved on the server ({exc.strerror}). "
                             "Check that UPLOAD_DIR exists and is writable.") from exc

    document = Document(
        client_id=client.id, original_filename=Path(item.filename).name[:255], stored_path=str(stored),
        sha256=item.sha, mime_type=item.mime, size_bytes=len(item.data), uploaded_by_id=user_id,
        raw_text=outcome.text, text_source=outcome.source,
        page_count=outcome.page_count or count_pages(item.data, item.mime),
    )
    session.add(document)
    session.flush()
    session.add(AuditLog(client_id=client.id, user_id=user_id, action="upload", entity_type="document",
                         entity_id=document.id, new_value=document.original_filename))

    if outcome.extraction is None:
        document.status = DocumentStatus.FAILED
        document.error = outcome.error or "The document could not be read."
        session.commit()
        return IngestResult(document, None)

    invoice = build_invoice(client, document, outcome.extraction.fields, outcome.extraction.method)
    if outcome.confidence:
        invoice.field_confidence = json.dumps(outcome.confidence)
    if invoice.invoice_date:
        invoice.financial_year_id = get_or_create_fy(session, client.id, invoice.invoice_date).id
    session.add(invoice)
    document.status = DocumentStatus.EXTRACTED
    session.flush()
    note = outcome.extraction.method
    if outcome.doubts:
        note += " (local reading was doubtful: " + "; ".join(outcome.doubts) + ")"
    session.add(AuditLog(client_id=client.id, user_id=user_id, action="extract", entity_type="invoice",
                         entity_id=invoice.id, new_value=note))
    findings = run_validation(session, invoice)
    session.commit()
    log.info("Extracted %s as invoice %s using %s; %d of %d checks failed", item.filename, invoice.id,
             outcome.extraction.method, sum(not f.passed for f in findings), len(findings))
    return IngestResult(document, invoice)


def ingest_files(
    session: Session,
    *,
    client: Client,
    files: list[tuple[str, bytes]],
    upload_dir: Path,
    max_bytes: int,
    pipeline: Pipeline,
    user_id: int | None = None,
    workers: int = 4,
    max_pages: int = 30,
    max_pixels: int = 60_000_000,
) -> tuple[list[IngestResult], list[str]]:
    """Check every file, read and extract the new ones in parallel, then save them in order."""
    results: list[IngestResult] = []
    rejected: list[str] = []
    todo: list[Checked] = []
    seen: set[str] = set()
    for filename, data in files:
        try:
            checked = check_upload(session, client, filename, data, max_bytes, max_pages, max_pixels)
        except UploadRejected as exc:
            rejected.append(str(exc))
            continue
        if isinstance(checked, Document):
            results.append(IngestResult(checked, checked.invoice, already_uploaded=True))
        elif checked.sha in seen:
            continue  # the same file twice in one batch
        else:
            seen.add(checked.sha)
            todo.append(checked)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        outcomes = list(pool.map(lambda item: pipeline.run(item.filename, item.data, item.mime), todo))

    for item, outcome in zip(todo, outcomes):
        try:
            results.append(store(session, client, item, outcome, upload_dir, user_id))
        except UploadRejected as exc:
            session.rollback()
            rejected.append(str(exc))
    return results, rejected


def ingest_file(session: Session, *, client: Client, filename: str, data: bytes, upload_dir: Path,
                max_bytes: int, pipeline: Pipeline, user_id: int | None = None) -> IngestResult:
    """Ingest one file; raises UploadRejected if it is not accepted."""
    results, rejected = ingest_files(session, client=client, files=[(filename, data)], upload_dir=upload_dir,
                                     max_bytes=max_bytes, pipeline=pipeline, user_id=user_id, workers=1)
    if rejected:
        raise UploadRejected(rejected[0])
    return results[0]
