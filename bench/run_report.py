"""End-to-end accuracy on the 150 samples: upload every file the way the app does, then compare what was
stored and flagged with the truth files. Calls no paid service (the local reader only).

Usage:
    python -m bench.run_report [--report docs/accuracy-report.md] [--limit N]
"""

import argparse
import json
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import init_db, make_engine, make_session_factory
from app.models import Client, Invoice, InvoiceStatus, Severity
from app.money import to_paise
from app.services.ingest import ingest_files
from app.services.ocr import build_ocr_engine
from app.services.pipeline import build_pipeline

FIELDS = ["supplier_name", "supplier_gstin", "buyer_name", "buyer_gstin", "invoice_number", "place_of_supply",
          "invoice_date", "taxable_value", "cgst", "sgst", "igst", "round_off", "total", "line_items"]
COLUMN = {"taxable_value": "taxable_paise", "cgst": "cgst_paise", "sgst": "sgst_paise", "igst": "igst_paise",
          "round_off": "round_off_paise", "total": "total_paise"}
EXPECTED_RULE = {
    "gstin_checksum": "SUPPLIER_GSTIN", "tax_split_mismatch": "CGST_EQ_SGST", "wrong_tax_type": "SUPPLY_TYPE",
    "tax_amount_mismatch": "TAX_AMOUNT", "line_total_mismatch": "LINE_AMOUNT", "wrong_grand_total": "TOTAL",
    "duplicate": "DUPLICATE",
}


def norm(value) -> str:
    return " ".join((value or "").split()).casefold()


def matches(field: str, truth: dict, invoice: Invoice) -> bool:
    expected = truth[field]
    if field in COLUMN:
        return (getattr(invoice, COLUMN[field]) or 0) == (to_paise(expected) or 0)
    if field == "invoice_date":
        return invoice.invoice_date is not None and invoice.invoice_date.isoformat() == expected
    if field == "line_items":
        got = invoice.line_items
        return len(got) == len(expected) and all(
            g.taxable_paise == to_paise(e["taxable_value"]) and (g.hsn_sac or "") == e["hsn_sac"]
            for g, e in zip(got, expected))
    return norm(getattr(invoice, field)) == norm(expected)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--report", type=Path)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    base = get_settings()
    settings = Settings(extractor="local", sarvam_api_key="", ocr_engine=base.ocr_engine,
                        tesseract_cmd=base.tesseract_cmd, liteparse_model_dir=base.liteparse_model_dir, _env_file=None)
    ocr = build_ocr_engine(settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)
    pipeline = build_pipeline(settings, ocr)
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((args.samples / "truth").glob("*.json"))]
    if args.limit:
        truths = truths[: args.limit]

    work = Path(tempfile.mkdtemp(prefix="gst-report-"))
    engine = make_engine(f"sqlite:///{work / 'report.db'}")
    init_db(engine)
    started = time.perf_counter()
    with make_session_factory(engine)() as session:
        clients = {}
        for record in json.loads((args.samples / "clients.json").read_text(encoding="utf-8")):
            client = Client(name=record["name"], gstin=record["gstin"], state_code=record["state_code"])
            session.add(client)
            clients[record["gstin"]] = client
        session.commit()

        by_client: dict[str, list[tuple[str, bytes]]] = defaultdict(list)
        for truth in truths:
            path = args.samples / truth["file"]
            by_client[truth["client_gstin"]].append((path.name, path.read_bytes()))
        for gstin, files in by_client.items():
            _, rejected = ingest_files(session, client=clients[gstin], files=files, upload_dir=work / "uploads",
                                       max_bytes=settings.max_upload_bytes, pipeline=pipeline)
            if rejected:
                print("rejected:", rejected)

        stored = {}
        for invoice in session.scalars(select(Invoice)):
            stored[invoice.document.original_filename.rsplit(".", 1)[0]] = invoice
        elapsed = time.perf_counter() - started

        hits = defaultdict(lambda: defaultdict(int))
        counts = Counter()
        misses = []
        detected = Counter()
        planted = Counter()
        missed_errors = []
        clean = clean_flagged = 0
        false_alarms = Counter()
        unread, same_file = [], []
        clean_flagged_reading = 0
        for truth in truths:
            invoice = stored.get(truth["sample_id"])
            if invoice is None:
                if "duplicate" in truth["planted_errors"]:
                    planted["duplicate"] += 1
                    detected["duplicate"] += 1
                    same_file.append(truth["sample_id"])
                else:
                    unread.append(truth["sample_id"])
                continue
            fmt = truth["format"]
            counts[fmt] += 1
            reading_wrong = False
            for field in FIELDS:
                ok = matches(field, truth["fields"], invoice)
                hits[fmt][field] += ok
                if not ok:
                    misses.append(f"{truth['sample_id']} {field}")
                    reading_wrong = True
            failed = {r.rule_code for r in invoice.validation_results if not r.passed}
            errors = {r.rule_code for r in invoice.validation_results
                      if not r.passed and r.severity == Severity.ERROR}
            kinds = truth["planted_errors"]
            for kind in kinds:
                planted[kind] += 1
                if EXPECTED_RULE[kind] in failed:
                    detected[kind] += 1
                else:
                    where = "still in Query" if invoice.status == InvoiceStatus.NEEDS_REVIEW else "in Checked"
                    missed_errors.append(f"{truth['sample_id']} {kind} ({where})")
            if not kinds:
                clean += 1
                if errors:
                    clean_flagged += 1
                    clean_flagged_reading += reading_wrong
                    false_alarms.update(errors)

    routing = Counter()
    with make_session_factory(engine)() as session:
        for invoice in session.scalars(select(Invoice)):
            routing[invoice.status] += 1
    engine.dispose()

    total_docs = sum(counts.values())
    lines = ["# Extraction and validation accuracy on the sample set", "",
             f"{total_docs} sample invoices ({', '.join(f'{n} {f}' for f, n in sorted(counts.items()))}) uploaded through the "
             f"app's own upload path with the **local reader only** (no paid service), OCR engine: **{ocr.name}**. "
             f"Read time for all {total_docs}: {elapsed:.0f} s on a CPU.", "",
             "Regenerate with `python -m bench.run_report --report docs/accuracy-report.md`.", "",
             "## 1. Fields stored correctly", "",
             "| Field | " + " | ".join(f"{fmt} (n={counts[fmt]})" for fmt in sorted(counts)) + " |",
             "|---|" + "---|" * len(counts)]
    for field in FIELDS:
        lines.append(f"| {field} | " + " | ".join(f"{100 * hits[f][field] / counts[f]:.1f}%" for f in sorted(counts)) + " |")
    right = sum(sum(h.values()) for h in hits.values())
    lines += ["", f"Overall: **{right} of {total_docs * len(FIELDS)} fields correct "
                  f"({100 * right / max(total_docs * len(FIELDS), 1):.2f}%)**. Amounts compare equal in paise; "
                  "a tax line that is not printed counts as 0.00; line items are correct when the count, every "
                  "taxable value and every HSN/SAC match."]
    if unread:
        lines.append(f"Documents with no invoice stored: {', '.join(unread)}.")
    lines += ["", "## 2. Planted errors found by the checks", "",
              "Each sample error was planted on purpose. It counts as found when the check that should catch it "
              "failed on the stored invoice.", "", "| Planted error | Check | Planted | Found |", "|---|---|---|---|"]
    for kind in sorted(planted):
        lines.append(f"| {kind} | {EXPECTED_RULE[kind]} | {planted[kind]} | {detected[kind]} |")
    lines += ["", f"Overall: **{sum(detected.values())} of {sum(planted.values())} planted errors found**."]
    if same_file:
        lines.append(f"{', '.join(same_file)} {'is' if len(same_file) == 1 else 'are'} byte-identical to an earlier file, "
                     "so the upload itself refuses it as already uploaded; it never reaches the checks and is counted as found.")
    if missed_errors:
        lines += ["", "Not found: " + ", ".join(missed_errors) + ". A copy is missed when the reader misreads the "
                  "supplier GSTIN or invoice number, so it no longer matches the original."]
    lines += ["", f"Clean invoices raising an error-level check: **{clean_flagged} of {clean}**"
                  + (f" ({', '.join(f'{c} x{n}' for c, n in false_alarms.most_common())})." if false_alarms else ".")
              + (f" In {clean_flagged_reading} of these the reader had stored a wrong field (section 4), so the check "
                 "was right to refuse the reading." if clean_flagged else "")]
    lines += ["", "## 3. Where invoices end up", "",
              f"- Checked (no failing check): {routing[InvoiceStatus.READY]}",
              f"- Query (at least one failing check, for a person to look at): {routing[InvoiceStatus.NEEDS_REVIEW]}", ""]
    if misses:
        lines += ["## 4. Fields stored wrongly", "",
                  "These go to a person: a wrong GSTIN fails its checksum and a wrong amount fails the totals check, "
                  "and with a Sarvam key the document is read again by Sarvam first (see the README).", "",
                  f"{len(misses)} fields: " + ", ".join(misses[:120]) + (" ..." if len(misses) > 120 else "")]
    lines += ["", "## Limits of this measurement", "",
              "- The invoices are synthetic, made by this project's generator in 4 layouts, and the reader's rules "
              "were developed against them. Real invoices from real suppliers will be harder; treat these figures "
              "as a floor for the layouts covered, not a promise for all invoices.",
              "- Photos are rendered with skew, blur and noise but are not real camera images.",
              "- The paid Sarvam reader is not part of this run. With a key set, documents the local reader doubts "
              "are read again by Sarvam; `python -m bench.run_escalation_bench` counts how many that would be."]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
