"""Numbers for the processing dashboard."""

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Client, Document, DocumentStatus, Invoice, InvoiceStatus, ValidationResult

STATUS_ORDER = (InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.READY, InvoiceStatus.APPROVED, InvoiceStatus.REJECTED)


@dataclass
class ClientRow:
    client: Client
    counts: dict[str, int] = field(default_factory=dict)
    unreadable: int = 0
    approved_total_paise: int = 0

    @property
    def invoices(self) -> int:
        return sum(self.counts.values())

    @property
    def open_items(self) -> int:
        return self.counts.get(InvoiceStatus.NEEDS_REVIEW, 0) + self.counts.get(InvoiceStatus.READY, 0)


@dataclass
class Dashboard:
    totals: dict[str, int]
    unreadable: int
    rows: list[ClientRow]
    top_failures: list[tuple[str, str, int, int]]  # rule code, label, errors, warnings
    methods: list[tuple[str, int]]

    @property
    def invoices(self) -> int:
        return sum(self.totals.values())

    @property
    def documents(self) -> int:
        return self.invoices + self.unreadable


def build_dashboard(session: Session, client_ids: list[int] | None = None) -> Dashboard:
    """Counts across the given clients (all of them when None)."""
    def scoped(query, column):
        return query.where(column.in_(client_ids)) if client_ids is not None else query

    clients = session.scalars(scoped(select(Client), Client.id).order_by(Client.name)).all()
    rows = {c.id: ClientRow(c) for c in clients}

    for client_id, status, n in session.execute(scoped(
            select(Invoice.client_id, Invoice.status, func.count()).group_by(Invoice.client_id, Invoice.status),
            Invoice.client_id)):
        rows[client_id].counts[status] = n
    for client_id, n in session.execute(scoped(
            select(Document.client_id, func.count()).where(Document.status == DocumentStatus.FAILED)
            .group_by(Document.client_id), Document.client_id)):
        rows[client_id].unreadable = n
    for client_id, total in session.execute(scoped(
            select(Invoice.client_id, func.coalesce(func.sum(Invoice.total_paise), 0))
            .where(Invoice.status == InvoiceStatus.APPROVED).group_by(Invoice.client_id), Invoice.client_id)):
        rows[client_id].approved_total_paise = total

    totals = {status: sum(r.counts.get(status, 0) for r in rows.values()) for status in STATUS_ORDER}

    failures = scoped(
        select(ValidationResult.rule_code, func.max(ValidationResult.label), ValidationResult.severity, func.count())
        .join(Invoice, Invoice.id == ValidationResult.invoice_id)
        .where(ValidationResult.passed.is_(False), Invoice.status.in_(
            [InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.READY, InvoiceStatus.APPROVED]))
        .group_by(ValidationResult.rule_code, ValidationResult.severity), ValidationResult.client_id)
    by_rule: dict[str, list] = {}
    for code, label, severity, n in session.execute(failures):
        entry = by_rule.setdefault(code, [code, label, 0, 0])
        entry[2 if severity == "error" else 3] += n
    top = sorted(by_rule.values(), key=lambda e: -(e[2] + e[3]))[:8]

    methods = [(m or "unknown", n) for m, n in session.execute(scoped(
        select(Invoice.extraction_method, func.count()).group_by(Invoice.extraction_method)
        .order_by(func.count().desc()), Invoice.client_id))]

    return Dashboard(totals, sum(r.unreadable for r in rows.values()), list(rows.values()),
                     [tuple(t) for t in top], methods)
