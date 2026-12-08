"""Field-level extraction accuracy on the sample set.

Usage:
    python -m bench.run_extraction_bench [--ocr ocria-nano] [--extractor llm] [--report FILE]
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from app.config import get_settings
from app.services.extraction import LlmExtractor, RuleExtractor
from app.services.ocr import OcrUnavailable, build_ocr_engine
from app.services.reader import read_document, sniff_mime
from bench.compare import ALL_FIELDS, compare


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--extractor", choices=["rules", "llm"], default="rules")
    parser.add_argument("--limit", type=int, default=0, help="only the first N documents")
    parser.add_argument("--ocr", choices=["tesseract", "ocria-nano"], help="default: OCR_ENGINE from .env")
    parser.add_argument("--report", type=Path, help="write a Markdown report here")
    args = parser.parse_args()

    settings = get_settings()
    if args.extractor == "llm":
        if not settings.anthropic_api_key:
            parser.error("--extractor llm needs ANTHROPIC_API_KEY in .env")
        extractor = LlmExtractor(settings.anthropic_api_key, settings.anthropic_model)
    else:
        extractor = RuleExtractor()
    ocr = build_ocr_engine(args.ocr or settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)

    truths = sorted((args.samples / "truth").glob("*.json"))
    if args.limit:
        truths = truths[: args.limit]

    hits: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    counts: dict[str, int] = defaultdict(int)
    skipped: list[str] = []
    misses: list[str] = []
    seconds: dict[str, float] = defaultdict(float)

    for path in truths:
        truth = json.loads(path.read_text(encoding="utf-8"))
        data = (args.samples / truth["file"]).read_bytes()
        start = time.perf_counter()
        try:
            read = read_document(data, sniff_mime(data), ocr)
        except OcrUnavailable:
            skipped.append(truth["sample_id"])
            continue
        fields = extractor.extract(read.text).fields
        seconds[truth["format"]] += time.perf_counter() - start
        counts[truth["format"]] += 1
        for field, ok in compare(truth["fields"], fields).items():
            hits[truth["format"]][field] += ok
            if not ok:
                misses.append(f"{truth['sample_id']} {field}: expected {truth['fields'][field]!r}, "
                              f"got {getattr(fields, field)!r}")

    lines = [f"# Extraction accuracy ({extractor.method}, OCR: {ocr.name})", ""]
    lines.append("| Field | " + " | ".join(f"{fmt} (n={counts[fmt]})" for fmt in sorted(counts)) + " |")
    lines.append("|---|" + "---|" * len(counts))
    for field in ALL_FIELDS:
        cells = [f"{100 * hits[fmt][field] / counts[fmt]:.1f}%" for fmt in sorted(counts)]
        lines.append(f"| {field} | " + " | ".join(cells) + " |")
    total_hits = sum(sum(h.values()) for h in hits.values())
    total = sum(counts.values()) * len(ALL_FIELDS)
    lines += ["", f"Overall: {total_hits}/{total} fields correct ({100 * total_hits / max(total, 1):.1f}%)."]
    for fmt in sorted(counts):
        lines.append(f"Average time per {fmt}: {seconds[fmt] / counts[fmt]:.2f} s.")
    if skipped:
        lines.append(f"Skipped {len(skipped)} images: OCR engine {ocr.name} is not installed.")
    if misses:
        lines += ["", "## Misses", ""] + [f"- {m}" for m in misses[:200]]
    report = "\n".join(lines)
    print(report)
    if args.report:
        args.report.write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
