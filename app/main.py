"""FastAPI application: upload invoices for a client and see the extracted fields."""

import json
import logging
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.attention import gst_total, low_confidence_fields, supplier_name_read
from app.config import Settings, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import Client, Document, DocumentStatus, Invoice, InvoiceStatus
from app.money import format_inr
from app.services.pipeline import build_pipeline
from app.services.gstin import STATE_CODES, check_gstin
from app.services.ingest import ingest_files
from app.services.ocr import build_ocr_engine
from app.services.reader import PDF_MIME, render_pdf_page
from app.services.validation import failed_results

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("gst_inbox")

APP_DIR = Path(__file__).parent
SAMPLE_CLIENTS = APP_DIR.parent / "samples" / "clients.json"

templates = Jinja2Templates(directory=APP_DIR / "templates")
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def format_ist(value: datetime | None) -> str:
    """Show stored UTC times in Indian Standard Time."""
    if value is None:
        return ""
    if value.tzinfo is None:  # SQLite returns naive datetimes; they are stored as UTC
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST).strftime("%d %b %Y, %H:%M")


def format_stamp_date(value: datetime | None) -> str:
    """Date as a rubber stamp prints it: 08 DEC 26, in IST."""
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST).strftime("%d %b %y").upper()


templates.env.filters["inr"] = format_inr
templates.env.filters["stampdate"] = format_stamp_date
templates.env.filters["ist"] = format_ist
templates.env.globals["STATE_CODES"] = STATE_CODES
templates.env.globals.update(failed_results=failed_results, gst_total=gst_total,
                             low_confidence_fields=low_confidence_fields, supplier_name_read=supplier_name_read)


def seed_sample_clients(session: Session) -> None:
    """On an empty database, add the clients the sample invoices are addressed to."""
    if session.scalar(select(func.count(Client.id))) or not SAMPLE_CLIENTS.exists():
        return
    for c in json.loads(SAMPLE_CLIENTS.read_text(encoding="utf-8")):
        session.add(Client(name=c["name"], gstin=c["gstin"], state_code=c["state_code"]))
    session.commit()
    log.info("Added the sample clients from %s", SAMPLE_CLIENTS)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings.database_url)
        init_db(engine)
        app.state.engine = engine
        app.state.sessions = make_session_factory(engine)
        ocr = build_ocr_engine(settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)
        app.state.ocr = ocr
        app.state.pipeline = build_pipeline(settings, ocr)
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        with app.state.sessions() as session:
            seed_sample_clients(session)
        log.info("Extraction: %s", app.state.pipeline.description)
        yield
        engine.dispose()

    app = FastAPI(title="GST Invoice Inbox", lifespan=lifespan)
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    _add_routes(app)
    return app


def get_session(request: Request):
    with request.app.state.sessions() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def _client_or_404(session: Session, client_id: int) -> Client:
    client = session.get(Client, client_id)
    if client is None:
        raise HTTPException(404, "Client not found")
    return client


STATUS_TABS = [
    ("all", "All"),
    (InvoiceStatus.NEEDS_REVIEW, "Query"),
    (InvoiceStatus.READY, "Checked"),
    (InvoiceStatus.APPROVED, "Approved"),
    (InvoiceStatus.REJECTED, "Rejected"),
    ("unreadable", "Unreadable"),
]


def rail_context(session: Session, current_id: int | None) -> dict:
    """Clients with their invoice counts, for the left rail on every page."""
    counts = dict(session.execute(select(Invoice.client_id, func.count(Invoice.id)).group_by(Invoice.client_id)).all())
    clients = session.scalars(select(Client).order_by(Client.name)).all()
    return {"clients": clients, "client_counts": counts, "current_id": current_id}


def _add_routes(app: FastAPI) -> None:
    @app.get("/health")
    def health(request: Request, session: SessionDep):
        session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "ok",
            "ocr": request.app.state.ocr.name if request.app.state.ocr.is_available() else "not installed",
            "extraction": request.app.state.pipeline.description,
        }

    @app.get("/", response_class=HTMLResponse)
    def inbox(request: Request, session: SessionDep, client_id: int | None = None, status: str = "all",
              error: str | None = None, notice: str | None = None):
        rail = rail_context(session, client_id)
        clients = rail["clients"]
        current = next((c for c in clients if c.id == client_id), clients[0] if clients else None)
        rail["current_id"] = current.id if current else None
        if status not in {key for key, _ in STATUS_TABS}:
            status = "all"
        invoices, failed, tab_counts = [], [], {}
        if current:
            by_status = dict(session.execute(
                select(Invoice.status, func.count(Invoice.id)).where(Invoice.client_id == current.id)
                .group_by(Invoice.status)).all())
            failed = session.scalars(
                select(Document).where(Document.client_id == current.id, Document.status == DocumentStatus.FAILED)
                .order_by(Document.uploaded_at.desc())
            ).all()
            tab_counts = {key: by_status.get(key, 0) for key, _ in STATUS_TABS}
            tab_counts["all"] = sum(by_status.values())
            tab_counts["unreadable"] = len(failed)
            if status != "unreadable":
                query = select(Invoice).where(Invoice.client_id == current.id).options(
                    selectinload(Invoice.validation_results))
                if status != "all":
                    query = query.where(Invoice.status == status)
                invoices = session.scalars(query.order_by(Invoice.created_at.desc()).limit(500)).all()
        return templates.TemplateResponse(
            request, "inbox.html",
            {**rail, "current": current, "invoices": invoices, "failed": failed, "error": error, "notice": notice,
             "status": status, "tabs": STATUS_TABS, "tab_counts": tab_counts,
             "max_mb": request.app.state.settings.max_upload_mb},
        )

    @app.post("/clients")
    def add_client(request: Request, session: SessionDep, name: Annotated[str, Form()], gstin: Annotated[str, Form()]):
        gstin = gstin.strip().upper()
        check = check_gstin(gstin)
        if not check.ok:
            return RedirectResponse("/?" + urlencode({"error": check.message}), status_code=303)
        if session.scalar(select(Client).where(Client.gstin == gstin)):
            return RedirectResponse("/?" + urlencode({"error": f"A client with GSTIN {gstin} already exists."}),
                                    status_code=303)
        client = Client(name=name.strip(), gstin=gstin, state_code=gstin[:2])
        session.add(client)
        session.commit()
        return RedirectResponse(f"/?client_id={client.id}", status_code=303)

    @app.post("/clients/{client_id}/upload")
    async def upload(request: Request, session: SessionDep, client_id: int,
                     files: Annotated[list[UploadFile], File()]):
        client = _client_or_404(session, client_id)
        settings: Settings = request.app.state.settings
        # One byte past the limit is enough to detect an oversized file.
        received = [(f.filename or "upload", await f.read(settings.max_upload_bytes + 1)) for f in files]
        results, rejected = await run_in_threadpool(
            ingest_files, session, client=client, files=received, upload_dir=settings.upload_dir,
            max_bytes=settings.max_upload_bytes, pipeline=request.app.state.pipeline,
        )
        if len(results) == 1 and results[0].invoice and not rejected:
            return RedirectResponse(f"/invoices/{results[0].invoice.id}", status_code=303)
        query = {"client_id": client.id}
        done = sum(1 for r in results if r.invoice and not r.already_uploaded)
        unreadable = sum(1 for r in results if r.invoice is None)
        repeats = sum(1 for r in results if r.already_uploaded)
        parts = [f"{done} invoice{'s' if done != 1 else ''} extracted"]
        if unreadable:
            parts.append(f"{unreadable} could not be read")
        if repeats:
            parts.append(f"{repeats} already uploaded")
        if results:
            query["notice"] = ", ".join(parts) + "."
        if rejected:
            query["error"] = " ".join(rejected)
        return RedirectResponse("/?" + urlencode(query), status_code=303)

    @app.get("/invoices/{invoice_id}", response_class=HTMLResponse)
    def invoice_detail(request: Request, session: SessionDep, invoice_id: int):
        invoice = session.get(Invoice, invoice_id)
        if invoice is None:
            raise HTTPException(404, "Invoice not found")
        client = session.get(Client, invoice.client_id)
        return templates.TemplateResponse(
            request, "invoice.html",
            {**rail_context(session, client.id), "invoice": invoice, "client": client, "document": invoice.document,
             "supplier_check": check_gstin(invoice.supplier_gstin),
             "buyer_check": check_gstin(invoice.buyer_gstin)},
        )

    @app.get("/documents/{document_id}/file")
    def document_file(session: SessionDep, document_id: int):
        document = session.get(Document, document_id)
        if document is None or not Path(document.stored_path).exists():
            raise HTTPException(404, "Document not found")
        return FileResponse(document.stored_path, media_type=document.mime_type,
                            headers={"Content-Disposition": "inline"})

    @app.get("/documents/{document_id}/pages/{page_number}.png")
    def document_page(session: SessionDep, document_id: int, page_number: int):
        document = session.get(Document, document_id)
        if document is None or document.mime_type != PDF_MIME or not Path(document.stored_path).exists():
            raise HTTPException(404, "Document not found")
        try:
            png = render_pdf_page(document.stored_path, page_number)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


app = create_app()
