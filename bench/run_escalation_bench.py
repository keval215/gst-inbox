"""How many documents the local path would send to Sarvam, and why. Calls no paid service.

Usage:
    python -m bench.run_escalation_bench [--ocr tesseract]
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from app.config import get_settings
from app.services.extraction import RuleExtractor
from app.services.ocr import build_ocr_engine
from app.services.pipeline import Pipeline
from app.services.reader import sniff_mime
from app.services.selfcheck import doubts
from bench.compare import compare


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--ocr", choices=["auto", "tesseract", "ocria-nano"])
    parser.add_argument("--price-per-page", type=float, default=1.0, help="rupees, Sarvam basic")
    args = parser.parse_args()

    settings = get_settings()
    ocr = build_ocr_engine(args.ocr or settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)
    local = Pipeline(ocr=ocr, text_extractor=RuleExtractor())

    rows = []
    for path in sorted((args.samples / "truth").glob("*.json")):
        truth = json.loads(path.read_text(encoding="utf-8"))
        data = (args.samples / truth["file"]).read_bytes()
        out = local.run(truth["file"], data, sniff_mime(data))
        reasons = doubts(out.extraction.fields) if out.extraction else ["could not be read"]
        fields_ok = all(compare(truth["fields"], out.extraction.fields).values()) if out.extraction else False
        rows.append((truth, reasons, fields_ok))

    def summary(subset, label):
        sent = [r for r in subset if r[1]]
        print(f"{label}: {len(subset)} documents, {len(sent)} sent to Sarvam")
        return sent

    clean = [r for r in rows if not r[0]["planted_errors"]]
    planted = [r for r in rows if r[0]["planted_errors"]]
    print(f"Local OCR: {ocr.name}\n")
    sent_clean = summary(clean, "Clean samples      ")
    sent_planted = summary(planted, "Planted-error ones ")
    total_sent = len(sent_clean) + len(sent_planted)
    print(f"\nTotal escalated: {total_sent}/{len(rows)} "
          f"(about Rs {total_sent * args.price_per_page:.0f} at Rs {args.price_per_page:g} per page)")
    wrong_kept = [r for r in rows if not r[1] and not r[2]]
    print(f"Kept locally but with a field wrong: {len(wrong_kept)}")
    for truth, _, _ in wrong_kept[:10]:
        print(f"  {truth['sample_id']} ({truth['format']})")

    print("\nWhy clean samples were escalated:")
    for reason, n in Counter(r for _, reasons, _ in sent_clean for r in reasons).most_common():
        print(f"  {n:3}  {reason}")
    by_type = Counter(t["planted_errors"][0] for t, reasons, _ in planted if reasons)
    all_types = Counter(t["planted_errors"][0] for t, _, _ in planted)
    print("\nPlanted errors caught by the self-check (escalated):")
    for kind, n in sorted(all_types.items()):
        print(f"  {kind:<22}{by_type.get(kind, 0)}/{n}")


if __name__ == "__main__":
    main()
