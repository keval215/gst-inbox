"""OCR time per image, and how many key printed values the OCR text contains.

Usage:
    python -m bench.run_ocr_bench [--engine ocria-nano] [--limit 5]
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from PIL import Image

from app.config import get_settings
from app.money import format_inr, to_paise
from app.services.ocr import OcrEngine, build_ocr_engine

KEY_FIELDS = ["supplier_gstin", "buyer_gstin", "invoice_number", "taxable_value", "total"]


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).upper()


def key_values(fields: dict) -> dict[str, str]:
    out = {}
    for name in KEY_FIELDS:
        value = fields[name]
        if name in ("taxable_value", "total"):
            value = format_inr(to_paise(value))  # as printed: 1,23,456.70
        out[name] = value
    return out


def run(engine: OcrEngine, samples: Path, limit: int) -> None:
    truths = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((samples / "truth").glob("*.json"))]
    images = [t for t in truths if t["format"] == "image"][: limit or None]
    total_time = 0.0
    found_total = 0
    for t in images:
        image = Image.open(samples / t["file"])
        start = time.perf_counter()
        text = engine.ocr(image)
        elapsed = time.perf_counter() - start
        total_time += elapsed
        squashed = _squash(text)
        values = key_values(t["fields"])
        found = [name for name, v in values.items() if _squash(v) in squashed]
        found_total += len(found)
        missing = sorted(set(values) - set(found))
        print(f"{t['sample_id']}  {elapsed:5.2f} s  {len(found)}/{len(values)} key values"
              + (f"  missing: {', '.join(missing)}" if missing else ""))
    if images:
        print(f"\n{engine.name}: {len(images)} images, average {total_time / len(images):.2f} s, "
              f"key values found {found_total}/{len(images) * len(KEY_FIELDS)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--engine", choices=["tesseract", "ocria-nano"], help="default: OCR_ENGINE from .env")
    args = parser.parse_args()

    settings = get_settings()
    engine = build_ocr_engine(args.engine or settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)
    if not engine.is_available():
        sys.exit(f"OCR engine {engine.name} is not installed. See README, 'OCR engines'.")
    run(engine, args.samples, args.limit)


if __name__ == "__main__":
    main()
