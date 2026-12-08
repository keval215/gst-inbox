# GST Invoice Inbox

A purchase-invoice inbox for CA firms. Staff upload PDFs, scans and phone photos of a
client's purchase invoices; the app reads the fields (GSTINs, invoice number, date, place of
supply, taxable value, CGST/SGST/IGST, total, line items), checks them against GST rules, and
sends doubtful ones to a review queue before export to CSV and Tally.

> **Status: work in progress (Day 1 of 5).** Upload, text reading, field extraction and the
> invoice page work. Validation rules, the review queue, exports and logins come next; see
> [CHANGELOG.md](CHANGELOG.md).

## Run with Docker (recommended)

Docker includes Tesseract OCR, so photos and scans work without extra setup.

```
cp .env.example .env        # optional: add ANTHROPIC_API_KEY
docker compose up --build
```

Open http://localhost:8000. Data is kept in the `gst_data` Docker volume.

## Run without Docker

Needs Python 3.12 or newer.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r requirements.txt
copy .env.example .env            # Windows (macOS / Linux: cp .env.example .env)
uvicorn app.main:app --port 8000
```

### OCR engines

Only needed for scans and photos; text PDFs are read directly. Choose one with `OCR_ENGINE` in `.env`.

**Tesseract (fallback, Apache-2.0)**

- Windows: `winget install UB-Mannheim.TesseractOCR`, then set
  `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`.
  The installer always installs to `C:\Program Files`. To keep it on another drive, copy that
  folder (for example to `D:\models\tesseract`), uninstall, and point `TESSERACT_CMD` at the copy.
- macOS: `brew install tesseract`
- Ubuntu / Debian: `sudo apt install tesseract-ocr`

**OCRia-nano-1 (used first when installed)**

LlamaIndex's 8.1M-parameter CPU OCR model, run through LiteParse. On the 50 sample photos it
reads 99% of fields correctly against 93% for Tesseract, at about 0.9 s per page. Its licence
(a modified OpenRAIL-M, shipped with the model) allows research and benchmarking but not use as
part of a document-extraction product. Commercial use needs a licence from LlamaIndex;
set `OCR_ENGINE=tesseract` to avoid it.

```
pip install -r requirements-optional.txt
$env:LITEPARSE_MODEL_DIR = "D:\models\liteparse"     # PowerShell; where the weights are stored
lit models pull ocria-nano
```

Then set `OCR_ENGINE=ocria-nano` and `LITEPARSE_MODEL_DIR=D:\models\liteparse` in `.env`.

## How invoices are read

Free local reading comes first; a paid reader is used only when the local result is doubtful.

1. **Read the page, on your computer.** Text PDFs are read directly. Scans and photos go
   through OCR on the CPU: OCRia-nano when installed, otherwise Tesseract.
2. **Pick out the fields with rules.** No LLM is needed: the rules find GSTINs, invoice number,
   date, place of supply, amounts and table rows in the text.
3. **Self-check.** The result is doubtful if a required field is missing, a GSTIN fails its
   checksum, taxable value plus taxes does not equal the total, CGST differs from SGST, or the
   line items do not add up.
4. **Only doubtful documents go to Sarvam Document AI** (about Rs 1 per page), which reads the
   original file and returns a confidence for every field. Fields below 85% are marked "Check".
   Without a `SARVAM_API_KEY`, or with `EXTRACTOR=local`, nothing is ever sent out.

On the 150 samples with OCRia-nano: 104 are settled locally at no cost and 46 go to Sarvam
(about Rs 46). Of those 46, 32 are invoices with a real planted error (Sarvam confirms what is
printed) and 14 are photos where OCR dropped a value. No sample is kept locally with a wrong
field. Measure it yourself with `python -m bench.run_escalation_bench`; it calls no paid service.

`EXTRACTOR=sarvam` sends every document to Sarvam; `EXTRACTOR=claude` uses Claude instead of
the rules in step 2. If a paid call fails, the local result is kept and its doubts are shown.
Documents sent to Sarvam are processed on Sarvam's servers in India; Sarvam reports keeping
them for 8 days.

Note for Windows: an environment variable such as `SARVAM_API_KEY` set in Windows overrides `.env`.
If the app reports "Sarvam rejected the API key", check `[Environment]::GetEnvironmentVariable('SARVAM_API_KEY','User')`.

## Configuration

All settings are in `.env` (see `.env.example`):

| Setting | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/gst_inbox.db` | SQLite database file |
| `UPLOAD_DIR` | `./data/uploads` | Where uploaded files are stored |
| `MAX_UPLOAD_MB` | `15` | Largest file accepted |
| `EXTRACTOR` | `auto` | `auto` (local first, Sarvam for doubtful documents), `local`, `sarvam` or `claude` |
| `SARVAM_API_KEY` | empty | Sarvam Document AI key, for the paid second reading |
| `SARVAM_MODE` | `basic` | `basic` (about Rs 1 per page) or `advanced` (Rs 2.50 per page) |
| `ANTHROPIC_API_KEY` | empty | With a key, Claude structures the fields. Without one, the built-in rule-based extractor is used. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model used for extraction |
| `OCR_ENGINE` | `auto` | `auto` (OCRia-nano if installed, else Tesseract), `ocria-nano` or `tesseract` |
| `TESSERACT_CMD` | empty | Path to `tesseract` if it is not on PATH |
| `LITEPARSE_MODEL_DIR` | empty | Folder holding the OCRia-nano weights |

`GET /health` reports whether the database, OCR and extraction are available.

## Sample data

`samples/` holds 150 synthetic purchase invoices for three sample clients: 100 text PDFs and
50 photo-like JPEGs, in three different layouts. 63 of them carry one planted error each
(9 of every type): wrong GSTIN check character, unequal CGST and SGST, IGST on an
intra-state supply, tax not matching the rate, a wrong line amount, a wrong grand total, and
duplicates. Each document has a `samples/truth/<id>.json` with the printed values and the
planted error. All names and GSTINs are invented.

The three sample clients are added automatically on first start. To regenerate the set:

```
python -m generator.make_samples --count 150 --seed 2026
```

## Tests and benchmarks

```
pytest
python -m bench.run_extraction_bench     # field-level accuracy against the truth files
python -m bench.run_ocr_bench            # OCR time and recall on the sample images
python -m bench.run_ocr_bench --engine ocria-nano
python -m bench.run_extraction_bench --ocr ocria-nano --report bench/accuracy.md
```

## Project layout

```
app/            FastAPI app: models, services (GSTIN, reading, extraction, ingest), templates
generator/      synthetic invoice generator
bench/          extraction and OCR benchmarks
tests/          automated tests
samples/        the generated sample invoices and truth files
```
