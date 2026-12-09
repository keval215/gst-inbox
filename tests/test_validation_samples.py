"""Every planted error in the 150 sample invoices is flagged with the right rule, and clean ones raise nothing."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.models import Client, Invoice, LineItem
from app.money import to_paise
from app.services.ingest import get_or_create_fy
from app.services.validation import run_validation
from tests.helpers import TODAY, add_invoice

TRUTH = sorted((Path(__file__).parent.parent / "samples" / "truth").glob("*.json"))

EXPECTED_RULE = {
    "gstin_checksum": "SUPPLIER_GSTIN",
    "tax_split_mismatch": "CGST_EQ_SGST",
    "wrong_tax_type": "SUPPLY_TYPE",
    "tax_amount_mismatch": "TAX_AMOUNT",
    "line_total_mismatch": "LINE_AMOUNT",
    "wrong_grand_total": "TOTAL",
    "duplicate": "DUPLICATE",
}


def invoice_from_truth(fields: dict) -> Invoice:
    return Invoice(
        supplier_name=fields["supplier_name"], supplier_gstin=fields["supplier_gstin"],
        buyer_name=fields["buyer_name"], buyer_gstin=fields["buyer_gstin"], invoice_number=fields["invoice_number"],
        invoice_date=date.fromisoformat(fields["invoice_date"]), place_of_supply=fields["place_of_supply"],
        taxable_paise=to_paise(fields["taxable_value"]), cgst_paise=to_paise(fields["cgst"]),
        sgst_paise=to_paise(fields["sgst"]), igst_paise=to_paise(fields["igst"]),
        cess_paise=to_paise(fields["cess"]), round_off_paise=to_paise(fields["round_off"]),
        total_paise=to_paise(fields["total"]),
        line_items=[LineItem(line_no=n, description=row["description"], hsn_sac=row["hsn_sac"],
                             quantity=row["quantity"], unit_price_paise=to_paise(row["unit_price"]),
                             taxable_paise=to_paise(row["taxable_value"]), gst_rate_bp=round(row["gst_rate"] * 100))
                    for n, row in enumerate(fields["line_items"], start=1)],
    )


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory):
    """Validate every sample in the order it would be uploaded; returns {sample_id: (truth, failed rule codes)}."""
    from app.db import init_db, make_engine, make_session_factory

    engine = make_engine(f"sqlite:///{tmp_path_factory.mktemp('db') / 'samples.db'}")
    init_db(engine)
    results = {}
    with make_session_factory(engine)() as session:
        clients: dict[str, Client] = {}
        for path in TRUTH:
            truth = json.loads(path.read_text(encoding="utf-8"))
            gstin = truth["client_gstin"]
            if gstin not in clients:
                clients[gstin] = Client(name=truth["fields"]["buyer_name"], gstin=gstin, state_code=gstin[:2])
                session.add(clients[gstin])
                session.flush()
            invoice = invoice_from_truth(truth["fields"])
            fy = get_or_create_fy(session, clients[gstin].id, invoice.invoice_date)
            add_invoice(session, clients[gstin], invoice, fy, f"{truth['sample_id']}.pdf")
            findings = run_validation(session, invoice, TODAY)
            results[truth["sample_id"]] = (truth, {f.code: f for f in findings if not f.passed})
    engine.dispose()
    return results


def test_the_sample_set_is_present():
    assert len(TRUTH) == 150


def test_every_planted_error_is_flagged_by_its_rule(outcomes):
    missed = [(sid, truth["planted_errors"][0]) for sid, (truth, codes) in outcomes.items()
              if truth["planted_errors"] and EXPECTED_RULE[truth["planted_errors"][0]] not in codes]
    assert missed == []


def test_clean_invoices_raise_no_flags(outcomes):
    noisy = {sid: sorted(codes) for sid, (truth, codes) in outcomes.items() if not truth["planted_errors"] and codes}
    assert noisy == {}


@pytest.mark.parametrize("error", sorted(EXPECTED_RULE))
def test_each_error_type_has_a_specific_message(outcomes, error):
    hits = [codes[EXPECTED_RULE[error]] for truth, codes in outcomes.values() if truth["planted_errors"] == [error]]
    assert len(hits) == 9
    assert all(f.message and f.label for f in hits)
    assert len({f.message for f in hits}) > 1  # messages carry the invoice's own numbers
