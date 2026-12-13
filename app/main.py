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

from app import __version__
from app.access import LoginRequired, authenticate, client_for, client_ids_for, is_admin, login_redirect_url, \
    visible_clients
from app.accounts import load_secret
from app.attention import gst_total, low_confidence_fields, supplier_name_read
from app.config import Settings, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import AuditLog, Client, Document, DocumentStatus, Invoice, InvoiceStatus, User
from app.money import format_inr
from app.services.pipeline import build_pipeline
from app.services.gstin import STATE_CODES, check_gstin
from app.services.ingest import ingest_files
from app.services import exports, review
from app.services.dashboard import build_dashboard
from app.services.ocr import build_ocr_engine
from app.services.reader import PDF_MIME, render_pdf_page
from app.services.validation import failed_results
from app.web_admin import add_admin_routes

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
templates.env.globals.update(rule_name=lambda code: review.RULE_NAMES.get(code, code),
                             rule_help=lambda code: review.RULE_HELP.get(code, ""),
                             failed_results=failed_results, gst_total=gst_total,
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
        app.state.secret = load_secret(settings.secret_key, settings.upload_dir.parent)
        with app.state.sessions() as session:
            seed_sample_clients(session)
            if not session.scalar(select(func.count(User.id))):
                log.warning("There are no users yet, so nobody can sign in. Run: python -m app.cli seed-demo "
                            "(sample data) or python -m app.cli create-user")
        log.info("Extraction: %s", app.state.pipeline.description)
        yield
        engine.dispose()

    app = FastAPI(title="GST Invoice Inbox", version=__version__, lifespan=lifespan, dependencies=[Depends(authenticate)])
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

    @app.exception_handler(LoginRequired)
    async def need_login(request: Request, exc: LoginRequired):
        return RedirectResponse(login_redirect_url(exc.next_url), status_code=303)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path != "/health":
            response.headers.setdefault("Cache-Control", "no-store" if request.method == "GET" and
                                        not request.url.path.startswith("/static") else "private")
        return response

    _add_routes(app)
    add_admin_routes(app, templates, SessionDep, rail_context)
    return app


def get_session(request: Request):
    with request.app.state.sessions() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def _client_or_404(session: Session, request: Request, client_id: int) -> Client:
    return client_for(session, request.state.user, client_id)


STATUS_TABS = [
    ("all", "All"),
    (InvoiceStatus.NEEDS_REVIEW, "Query"),
    (InvoiceStatus.READY, "Checked"),
    (InvoiceStatus.APPROVED, "Approved"),
    (InvoiceStatus.REJECTED, "Rejected"),
    ("unreadable", "Unreadable"),
]


def rail_context(session: Session, user: User, current_id: int | None) -> dict:
    """The clients this user may see with their invoice counts, for the left rail on every page."""
    clients = visible_clients(session, user)
    counts = dict(session.execute(select(Invoice.client_id, func.count(Invoice.id))
                                  .where(Invoice.client_id.in_([c.id for c in clients]))
                                  .group_by(Invoice.client_id)).all())
    return {"clients": clients, "client_counts": counts, "current_id": current_id, "user": user,
            "is_admin": is_admin(user)}


def _add_routes(app: FastAPI) -> None:
    @app.get("/health")
    def health(request: Request, session: SessionDep):
        session.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "version": __version__,
            "database": "ok",
            "ocr": request.app.state.ocr.name if request.app.state.ocr.is_available() else "not installed",
            "extraction": request.app.state.pipeline.description,
        }

    @app.get("/", response_class=HTMLResponse)
    def inbox(request: Request, session: SessionDep, client_id: int | None = None, status: str = "all",
              error: str | None = None, notice: str | None = None):
        rail = rail_context(session, request.state.user, client_id)
        clients = rail["clients"]
        if client_id is not None and all(c.id != client_id for c in clients):
            raise HTTPException(404, "Client not found")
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
        if not is_admin(request.state.user):
            raise HTTPException(403, "Only an administrator can add clients.")
        gstin = gstin.strip().upper()
        check = check_gstin(gstin)
        if not check.ok:
            return RedirectResponse("/?" + urlencode({"error": check.message}), status_code=303)
        if session.scalar(select(Client).where(Client.gstin == gstin)):
            return RedirectResponse("/?" + urlencode({"error": f"A client with GSTIN {gstin} already exists."}),
                                    status_code=303)
        client = Client(name=name.strip(), gstin=gstin, state_code=gstin[:2])
        session.add(client)
        session.flush()
        session.add(AuditLog(client_id=client.id, user_id=request.state.user.id, action="client_create",
                             entity_type="client", entity_id=client.id, new_value=f"{client.name} {client.gstin}"))
        session.commit()
        return RedirectResponse(f"/?client_id={client.id}", status_code=303)

    @app.post("/clients/{client_id}/upload")
    async def upload(request: Request, session: SessionDep, client_id: int,
                     files: Annotated[list[UploadFile], File()]):
        client = _client_or_404(session, request, client_id)
        settings: Settings = request.app.state.settings
        # One byte past the limit is enough to detect an oversized file.
        received = [(f.filename or "upload", await f.read(settings.max_upload_bytes + 1)) for f in files]
        results, rejected = await run_in_threadpool(
            ingest_files, session, client=client, files=received, upload_dir=settings.upload_dir,
            max_bytes=settings.max_upload_bytes, pipeline=request.app.state.pipeline,
            user_id=request.state.user.id, max_pages=settings.max_pdf_pages, max_pixels=settings.max_image_pixels,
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

    def _invoice_or_404(session: Session, request: Request, invoice_id: int) -> Invoice:
        invoice = session.get(Invoice, invoice_id)
        if invoice is None:
            raise HTTPException(404, "Invoice not found")
        client_for(session, request.state.user, invoice.client_id)
        return invoice

    def _back(invoice_id: int, **message: str) -> RedirectResponse:
        query = "?" + urlencode(message) if message else ""
        return RedirectResponse(f"/invoices/{invoice_id}{query}", status_code=303)

    @app.get("/invoices/{invoice_id}", response_class=HTMLResponse)
    def invoice_detail(request: Request, session: SessionDep, invoice_id: int,
                       error: str | None = None, notice: str | None = None):
        invoice = _invoice_or_404(session, request, invoice_id)
        client = session.get(Client, invoice.client_id)
        history = session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "invoice", AuditLog.entity_id == invoice.id,
                                   AuditLog.action != "validate")
            .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(30)
        ).all()
        who = {h.user_id for h in history if h.user_id}
        names = {u.id: u.full_name for u in session.scalars(select(User).where(User.id.in_(who)))} if who else {}
        return templates.TemplateResponse(
            request, "invoice.html",
            {**rail_context(session, request.state.user, client.id), "names": names, "invoice": invoice, "client": client, "document": invoice.document,
             "supplier_check": check_gstin(invoice.supplier_gstin), "buyer_check": check_gstin(invoice.buyer_gstin),
             "editable": invoice.status in review.EDITABLE_STATUSES, "history": history,
             "error": error, "notice": notice},
        )

    @app.post("/invoices/{invoice_id}/edit")
    async def invoice_edit(request: Request, session: SessionDep, invoice_id: int):
        invoice = _invoice_or_404(session, request, invoice_id)
        form = await request.form()
        try:
            changed = review.edit_invoice(session, invoice, {k: str(v) for k, v in form.items()}, user_id=request.state.user.id)
        except review.ReviewError as exc:
            session.rollback()
            return _back(invoice_id, error=str(exc))
        if not changed:
            return _back(invoice_id, notice="Nothing was changed.")
        return _back(invoice_id, notice=f"Saved and checked again: {len(changed)} field{'s' if len(changed) != 1 else ''} changed.")

    @app.post("/invoices/{invoice_id}/approve")
    def invoice_approve(request: Request, session: SessionDep, invoice_id: int,
                        override: Annotated[str, Form()] = ""):
        invoice = _invoice_or_404(session, request, invoice_id)
        try:
            review.approve(session, invoice, override=bool(override), user_id=request.state.user.id)
        except review.ReviewError as exc:
            return _back(invoice_id, error=str(exc))
        return _back(invoice_id, notice="Approved. It is now included in the exports.")

    @app.post("/invoices/{invoice_id}/reject")
    def invoice_reject(request: Request, session: SessionDep, invoice_id: int,
                       reason: Annotated[str, Form()] = ""):
        invoice = _invoice_or_404(session, request, invoice_id)
        try:
            review.reject(session, invoice, reason, user_id=request.state.user.id)
        except review.ReviewError as exc:
            return _back(invoice_id, error=str(exc))
        return _back(invoice_id, notice="Rejected. It no longer counts for duplicate checks or exports.")

    @app.post("/invoices/{invoice_id}/reopen")
    def invoice_reopen(request: Request, session: SessionDep, invoice_id: int):
        invoice = _invoice_or_404(session, request, invoice_id)
        try:
            review.reopen(session, invoice, user_id=request.state.user.id)
        except review.ReviewError as exc:
            return _back(invoice_id, error=str(exc))
        return _back(invoice_id, notice="Reopened and checked again.")

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard(request: Request, session: SessionDep):
        return templates.TemplateResponse(
            request, "dashboard.html",
            {**rail_context(session, request.state.user, None),
             "dash": build_dashboard(session, client_ids_for(session, request.state.user))})

    def _export_scope(session: Session, request: Request, client_id: int, month: str | None):
        client = _client_or_404(session, request, client_id)
        parsed = exports.parse_month(month) if month else None
        if month and not parsed:
            raise HTTPException(400, "Month must look like 2026-04")
        return client, exports.approved_invoices(session, client, parsed)

    def _download(session: Session, request: Request, client: Client, kind: str, month: str | None, count: int,
                  body: str | bytes, media_type: str, extension: str) -> Response:
        session.add(AuditLog(client_id=client.id, user_id=request.state.user.id, action="export", entity_type="client", entity_id=client.id,
                             new_value=f"{kind}{' ' + month if month else ''}: {count} invoices"))
        session.commit()
        slug = "".join(ch if ch.isalnum() else "-" for ch in client.name.lower()).strip("-")[:40] or "client"
        name = f"{slug}-{kind}{'-' + month if month else ''}.{extension}"
        return Response(body, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/clients/{client_id}/export/invoices.csv")
    def export_csv(request: Request, session: SessionDep, client_id: int, month: str | None = None):
        client, invoices = _export_scope(session, request, client_id, month)
        return _download(session, request, client, "invoices", month, len(invoices), exports.invoices_csv(invoices),
                         "text/csv; charset=utf-8", "csv")

    @app.get("/clients/{client_id}/export/tally.xml")
    def export_tally(request: Request, session: SessionDep, client_id: int, month: str | None = None):
        client, invoices = _export_scope(session, request, client_id, month)
        return _download(session, request, client, "tally", month, len(invoices), exports.tally_xml(client, invoices),
                         "application/xml", "xml")

    @app.get("/clients/{client_id}/export/register.csv")
    def export_register(request: Request, session: SessionDep, client_id: int, month: str | None = None):
        client, invoices = _export_scope(session, request, client_id, month)
        return _download(session, request, client, "register", month, len(invoices), exports.register_csv(client, invoices),
                         "text/csv; charset=utf-8", "csv")

    @app.get("/clients/{client_id}/register", response_class=HTMLResponse)
    def register_page(request: Request, session: SessionDep, client_id: int, month: str | None = None):
        client, invoices = _export_scope(session, request, client_id, month)
        months, grand = exports.build_register(invoices)
        return templates.TemplateResponse(
            request, "register.html",
            {**rail_context(session, request.state.user, client.id), "client": client, "month": month or "", "months": months,
             "grand": grand, "available_months": exports.available_months(session, client)})

    def _document_or_404(session: Session, request: Request, document_id: int) -> Document:
        document = session.get(Document, document_id)
        if document is None:
            raise HTTPException(404, "Document not found")
        client_for(session, request.state.user, document.client_id)
        return document

    @app.get("/documents/{document_id}/file")
    def document_file(request: Request, session: SessionDep, document_id: int):
        document = _document_or_404(session, request, document_id)
        if not Path(document.stored_path).exists():
            raise HTTPException(404, "Document not found")
        return FileResponse(document.stored_path, media_type=document.mime_type,
                            headers={"Content-Disposition": "inline"})

    @app.get("/documents/{document_id}/pages/{page_number}.png")
    def document_page(request: Request, session: SessionDep, document_id: int, page_number: int):
        document = _document_or_404(session, request, document_id)
        if document.mime_type != PDF_MIME or not Path(document.stored_path).exists():
            raise HTTPException(404, "Document not found")
        try:
            png = render_pdf_page(document.stored_path, page_number)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


app = create_app()
