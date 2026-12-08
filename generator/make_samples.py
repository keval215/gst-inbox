"""Generate the synthetic sample set (PDFs, photo-like JPEGs and truth files).

Usage:
    python -m generator.make_samples [--count 150] [--seed 2026] [--out samples]

Writes samples/invoices/<client>/<id>.pdf|.jpg, samples/truth/<id>.json,
samples/manifest.csv and samples/clients.json. The same seed gives the same files.
"""

import argparse
import csv
import json
import random
import re
import shutil
from datetime import date
from pathlib import Path

from app.money import to_rupees
from generator.catalog import Company, build_companies
from generator.invoices import (
    ERROR_TYPES,
    PrintedInvoice,
    make_clean_invoice,
    make_duplicate,
    plant_error,
    random_date,
)
from generator.render import LAYOUTS, photograph, render_pdf, save_jpeg

FY_START, FY_END = date(2026, 4, 1), date(2026, 11, 30)
ERROR_SHARE = 0.42  # share of invoices that carry a planted error
IMAGE_SHARE = 0.33  # share delivered as a photo instead of a PDF
NEEDS_INTRA_STATE = {"tax_split_mismatch"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def money(paise: int) -> str:
    return str(to_rupees(paise))


def truth_record(inv: PrintedInvoice, layout: str, file_rel: str, fmt: str) -> dict:
    return {
        "sample_id": inv.sample_id,
        "file": file_rel,
        "format": fmt,
        "layout": layout,
        "client_gstin": inv.buyer.gstin,
        "fields": {
            "supplier_name": inv.supplier.name,
            "supplier_gstin": inv.supplier_gstin_printed,
            "buyer_name": inv.buyer.name,
            "buyer_gstin": inv.buyer.gstin,
            "invoice_number": inv.invoice_number,
            "invoice_date": inv.invoice_date.isoformat(),
            "place_of_supply": inv.place_of_supply,
            "reverse_charge": False,
            "taxable_value": money(inv.taxable_paise),
            "cgst": money(inv.cgst_paise),
            "sgst": money(inv.sgst_paise),
            "igst": money(inv.igst_paise),
            "cess": "0.00",
            "round_off": money(inv.round_off_paise),
            "total": money(inv.total_paise),
            "line_items": [
                {
                    "description": l.description,
                    "hsn_sac": l.hsn_sac,
                    "quantity": l.quantity,
                    "unit_price": money(l.unit_price_paise),
                    "taxable_value": money(l.taxable_paise),
                    "gst_rate": l.gst_rate_bp / 100,
                }
                for l in inv.lines
            ],
        },
        "planted_errors": inv.planted_errors,
        "planted_error_descriptions": [ERROR_TYPES[e] for e in inv.planted_errors],
        "duplicate_of": inv.duplicate_of,
    }


def plan_errors(rng: random.Random, count: int) -> list[str | None]:
    """Spread the error types evenly over the set; None means a clean invoice."""
    n_errors = round(count * ERROR_SHARE)
    types = list(ERROR_TYPES)
    plan: list[str | None] = [types[i % len(types)] for i in range(n_errors)] + [None] * (count - n_errors)
    rng.shuffle(plan)
    # Keep the opening invoices clean so every duplicate has an earlier original to copy.
    head = min(10, count // 3)
    for i in range(head):
        if plan[i] is not None:
            j = next((k for k in range(head, count) if plan[k] is None), None)
            if j is None:
                plan[i] = None  # tiny sets: not enough clean invoices, drop this error
            else:
                plan[i], plan[j] = None, plan[i]
    return plan


def pick_supplier(rng: random.Random, suppliers: list[Company], buyer: Company, need_intra: bool) -> Company:
    pool = [s for s in suppliers if s.state_code == buyer.state_code] if need_intra else suppliers
    return rng.choice(pool)


def generate(out: Path, count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    clients, suppliers = build_companies(seed)
    if out.exists():
        shutil.rmtree(out)
    (out / "truth").mkdir(parents=True)

    serial: dict[str, int] = {}
    made: list[PrintedInvoice] = []
    duplicated: set[str] = set()
    records = []

    for n, error in enumerate(plan_errors(rng, count), start=1):
        sample_id = f"S{n:03d}"
        if error == "duplicate":
            candidates = [i for i in made if not i.planted_errors and i.sample_id not in duplicated]
            original = rng.choice(candidates)
            duplicated.add(original.sample_id)
            inv = make_duplicate(rng, sample_id, original)
        else:
            buyer = rng.choice(clients)
            supplier = pick_supplier(rng, suppliers, buyer, error in NEEDS_INTRA_STATE)
            prefix = "".join(w[0] for w in supplier.name.split()[:3]).upper()
            serial[prefix] = serial.get(prefix, rng.randint(10, 300)) + rng.randint(1, 9)
            number = f"{prefix}/26-27/{serial[prefix]:04d}"
            inv = make_clean_invoice(rng, sample_id, supplier, buyer, number, random_date(rng, FY_START, FY_END))
            if error and not plant_error(inv, error, rng):
                raise RuntimeError(f"Could not plant {error} on {sample_id}")
        made.append(inv)

        layout = rng.choice(LAYOUTS)
        as_image = rng.random() < IMAGE_SHARE
        folder = out / "invoices" / slug(inv.buyer.name)
        folder.mkdir(parents=True, exist_ok=True)
        pdf = render_pdf(inv, layout)
        if as_image:
            path = folder / f"{sample_id}.jpg"
            save_jpeg(photograph(pdf, rng), path)
        else:
            path = folder / f"{sample_id}.pdf"
            path.write_bytes(pdf)

        file_rel = path.relative_to(out).as_posix()
        record = truth_record(inv, layout, file_rel, "image" if as_image else "pdf")
        (out / "truth" / f"{sample_id}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        records.append(record)

    with (out / "manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["sample_id", "file", "format", "layout", "client_gstin", "planted_error", "duplicate_of"])
        for r in records:
            writer.writerow([r["sample_id"], r["file"], r["format"], r["layout"], r["client_gstin"],
                             ";".join(r["planted_errors"]), r["duplicate_of"] or ""])

    clients_json = [{"name": c.name, "gstin": c.gstin, "state_code": c.state_code, "address": c.address,
                     "folder": f"invoices/{slug(c.name)}"} for c in clients]
    (out / "clients.json").write_text(json.dumps(clients_json, indent=2), encoding="utf-8")
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("samples"))
    parser.add_argument("--count", type=int, default=150)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    records = generate(args.out, args.count, args.seed)
    errors: dict[str, int] = {}
    for r in records:
        for e in r["planted_errors"] or ["clean"]:
            errors[e] = errors.get(e, 0) + 1
    images = sum(r["format"] == "image" for r in records)
    print(f"Wrote {len(records)} invoices to {args.out} ({len(records) - images} PDF, {images} image)")
    for name, n in sorted(errors.items()):
        print(f"  {name:<22}{n}")


if __name__ == "__main__":
    main()
