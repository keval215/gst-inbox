# GST Invoice Inbox

A purchase-invoice inbox for CA firms. Staff upload PDFs, scans and phone photos of a
client's purchase invoices; the app reads the fields (GSTINs, invoice number, date, place of
supply, taxable value, CGST/SGST/IGST, total, line items), checks them against GST rules, and
sends doubtful ones to a review queue before export to CSV and Tally.

> **Version 1.0.0.** Upload, reading, GST checks, review with editing, exports, dashboard, logins and
> per-client access. See [CHANGELOG.md](CHANGELOG.md) and [Known limits](#known-limits).

## Run with Docker (recommended)

Docker includes Tesseract OCR, so photos and scans work without extra setup.

```
cp .env.example .env        # optional: add SARVAM_API_KEY
docker compose up --build
```

Open http://localhost:8000 and sign in (see "Sign in and clients" below). The first start loads the
demo data. Data is kept in the `gst_data` Docker volume. The Docker files have not been built on the
author's machine, which has no Docker; `python install.py` is the tested route.

## Run without Docker

Needs Python 3.12 or newer and an internet connection for the first setup.

```
python install.py
```

This creates `.venv`, installs the packages, downloads the OCR model (about 80 MB, stored in
`models/`), looks for Tesseract, and writes `.env`. It prints the command that starts the app,
or add `--run` to start it straight away. Use `--models-dir D:\models\liteparse` to keep the
model on another drive. Running it again is safe.

It also loads the demo data (3 clients, the 150 sample invoices read locally, 3 logins), which takes
about three minutes. Use `--no-demo` to skip it, then create the first administrator with
`python -m app.cli create-user NAME --name "Full Name" --role admin`.

### OCR engines

Only needed for scans and photos; text PDFs are read directly. Choose one with `OCR_ENGINE` in `.env`.

**Tesseract (fallback, Apache-2.0)**

- Windows: `winget install UB-Mannheim.TesseractOCR`, then set
  `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`.
  The installer always installs to `C:\Program Files`. To keep it on another drive, copy that
  folder (for example to `D:\models\tesseract`), uninstall, and point `TESSERACT_CMD` at the copy.
- macOS: `brew install tesseract`
- Ubuntu / Debian: `sudo apt install tesseract-ocr`

**OCRia-nano-1 (used first when installed; `install.py` sets it up)**

LlamaIndex's 8.1M-parameter CPU OCR model, run through LiteParse. On the 50 sample photos it
reads 99% of fields correctly against 93% for Tesseract, at about 0.8 s per page. Its licence
(a modified OpenRAIL-M, shipped with the model) allows research and benchmarking but not use as
part of a document-extraction product. Commercial use needs a licence from LlamaIndex;
set `OCR_ENGINE=tesseract` to avoid it.

To set it up by hand: `pip install -r requirements-optional.txt`, then `lit models pull ocria-nano`
with `LITEPARSE_MODEL_DIR` set to the folder for the weights.

Set `LITEPARSE_MODEL_DIR` in `.env` to that folder.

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

On the 150 samples with OCRia-nano: 123 are settled locally at no cost and 27 go to Sarvam
(about Rs 27). All 27 are invoices with a planted error, where Sarvam confirms what is printed. No
sample is kept locally with a wrong field. These samples are synthetic and the rules were built
against them, so real invoices will send more documents to Sarvam. Measure it yourself with
`python -m bench.run_escalation_bench`; it calls no paid service.

`EXTRACTOR=sarvam` sends every document to Sarvam. If a Sarvam call fails, the local result is
kept and its doubts are shown.
Documents sent to Sarvam are processed on Sarvam's servers in India; Sarvam reports keeping
them for 8 days.

Note for Windows: an environment variable such as `SARVAM_API_KEY` set in Windows overrides `.env`.
If the app reports "Sarvam rejected the API key", check `[Environment]::GetEnvironmentVariable('SARVAM_API_KEY','User')`.

## Sign in and clients

Everything except `/login` and `/health` needs a login. The demo data comes with three accounts
(demo only: change or deactivate them before real use):

| Username | Password | Sees |
|---|---|---|
| `admin` | `Admin@demo1` | every client, plus the Users and Audit log pages |
| `asha` | `Asha@demo1` | Kaveri Hardware and Sabarmati Textiles |
| `ravi` | `Ravi@demo1` | Deccan Office Supplies |

- **Per-client isolation.** Staff see only the clients an administrator ticked for them. Every page
  and download checks this; a client someone may not see answers 404, the same as one that does not
  exist. This covers invoices, original documents, exports, the register and the dashboard counts.
- **Administrators** add clients, add people, choose which clients each person sees, reset passwords,
  deactivate accounts and read the audit log (filter by client or action).
- **Passwords** are stored as salted scrypt hashes, at least 8 characters with a digit or capital.
  Changing a password signs that person out everywhere. Five wrong attempts for one username from one
  address lock it for five minutes (kept in memory, so a restart clears it).
- **Sessions** are signed, HTTP-only, same-site cookies that last 12 hours (`SESSION_HOURS`). The signing
  key is generated into `data/secret.key`, or set `SECRET_KEY`. Set `COOKIE_SECURE=true` behind https.
  Signing out clears the cookie; a copy of the cookie stays valid until it expires or the password changes.
- **Forms** refuse posts from other sites. Responses send `nosniff`, `X-Frame-Options` and `no-store`.
- **Uploads** are identified by their bytes, not their name, and refused when empty, over
  `MAX_UPLOAD_MB`, not a PDF/JPEG/PNG/TIFF/WebP, unreadable, password protected, over `MAX_PDF_PAGES`
  pages or over `MAX_IMAGE_PIXELS` pixels. Files are stored under a hash, never under the uploaded name.
- **Audit log.** Uploads, extraction, checks, every field edit with old and new value, approvals,
  rejections, exports, logins, failed logins, and user changes, each with who did it.

## Review and exports

Open an invoice to see the original on the left and its fields on the right.

- **Edit.** Every field and line item can be corrected. Saving re-runs all the checks, and the
  invoice moves between Query and Checked. Fields you edit lose their "Check" flag.
- **Why a check failed.** Each failed check shows its numbers, a plain explanation and a link to
  the field to fix.
- **Decide.** Approve or Reject (with a reason). Approving an invoice with failing errors needs the
  "approve anyway" box, and the failing checks are written to the history. Approved and rejected
  invoices are locked until reopened.
- **History.** Every edit (old and new value), approval, rejection and reopening is in the audit log
  and shown at the bottom of the invoice.

Exports use **approved invoices only**, for one client, optionally one month (`?month=2026-07`):

| Export | Where |
|---|---|
| Invoices CSV | `/clients/{id}/export/invoices.csv` |
| Monthly purchase register (page, and CSV with month subtotals) | `/clients/{id}/register` |
| Tally XML | `/clients/{id}/export/tally.xml` |

CSV files open correctly in Excel and spreadsheet formulas in names are defused. The Tally file has one
Purchase voucher per invoice: the supplier credited, `Purchase` debited with the taxable value, and
`Input CGST`, `Input SGST`, `Input IGST` or `Input Cess` debited with the tax. Any gap between the
total and its parts goes to `Round Off`, so every voucher balances. The ledgers are created in the
same file. The file follows the Tally Prime import format but has not been imported into a real
Tally installation yet; the team has not said which schema they use.

The **Dashboard** (left column) shows counts by status for every client, unreadable documents, the
checks that fail most, and how many invoices were read locally or by Sarvam.

## GST checks

Every invoice is checked as soon as it is read. Each failed check is explained next to the
document, with the numbers involved. An invoice with no failed check is **Checked**; any failed
check puts it in **Query** for review. Errors and warnings both route to review.

| Check | Fails when | |
|---|---|---|
| Required fields | supplier name, GSTIN, invoice number, date, taxable value or total was not read (a supplier GSTIN is not needed under reverse charge) | error |
| Supplier and buyer GSTIN | wrong format, state code or check character | error |
| Billed to the client | the buyer GSTIN is not the client's | error |
| Place of supply | missing or not a GST state code | error |
| Supply type | IGST on an intra-state supply, or CGST + SGST on an inter-state one | error |
| CGST = SGST | they differ by more than 2 paise | error |
| Tax amount | tax is not taxable value x the line rates, per rate | error |
| Line amount | quantity x rate is not the line amount (within Rs 1) | error |
| Lines add up | line amounts do not add up to the taxable value | error |
| Grand total | taxable value + taxes + cess + round-off is not the total (within Rs 1) | error |
| Invoice date | the date is in the future or before GST began (1 Jul 2017) | error |
| Duplicate | same supplier GSTIN and invoice number already in the client's financial year | error |
| Composition supplier | the document says composition scheme and shows GST (error), or says it with no tax: no input tax credit (warning). A "bill of supply" that shows GST is a warning | error / warning |
| GSTIN holder type | the PAN inside a GSTIN has an invalid holder letter | warning |
| Reverse charge | the invoice says reverse charge yet shows GST | warning |
| GST rate | a rate that is not a GST slab, or 12% / 28% on an invoice dated after 22 Sep 2025, when those slabs were withdrawn | warning |
| Cess | cess charged on an invoice dated after 1 Feb 2026, when the tobacco compensation cess ended | warning |
| Invoice number | more than 16 characters, or characters other than letters, numbers, hyphen and slash (Rule 46) | warning |
| HSN / SAC code | not 4, 6 or 8 digits, or a service code (99...) that is not 6 digits | warning |
| ITC deadline | the 30 November after the financial year (Section 16(4)) has passed | warning |
| Place of supply vs buyer's state | they differ | warning |
| Round-off | over Rs 1 | warning |
| Look-alike | same date and total as an earlier invoice from the same supplier or with the same number | warning |
| Reader unsure | Sarvam's confidence for a field is below 85% | warning |

Duplicates compare invoice numbers ignoring case, spaces and punctuation, only within one client
and one financial year, and ignore rejected invoices. Cess is included in the total check.
Composition and bill-of-supply checks read phrases in the document text, so they work only when the
document was read locally. [docs/gst-rules.md](docs/gst-rules.md) lists the rule behind each check,
how well it was verified (several official pages could not be opened) and what is not covered.

On the 150 samples, each of the 63 planted errors is flagged by the check for that error and none
of the 87 clean invoices raises a flag (`tests/test_validation_samples.py`).

## Configuration

All settings are in `.env` (see `.env.example`):

| Setting | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/gst_inbox.db` | SQLite database file |
| `UPLOAD_DIR` | `./data/uploads` | Where uploaded files are stored |
| `MAX_UPLOAD_MB` | `15` | Largest file accepted |
| `MAX_PDF_PAGES` | `30` | Most pages in one PDF |
| `MAX_IMAGE_PIXELS` | `60000000` | Largest photo, width times height |
| `SECRET_KEY` | empty | Signs login cookies; empty means a key is generated in `data/secret.key` |
| `SESSION_HOURS` | `12` | How long a login lasts |
| `COOKIE_SECURE` | `false` | Set `true` when served over https |
| `EXTRACTOR` | `auto` | `auto` (local first, Sarvam for doubtful documents), `local` or `sarvam` |
| `SARVAM_API_KEY` | empty | Sarvam Document AI key, for the paid second reading |
| `SARVAM_MODE` | `basic` | `basic` (about Rs 1 per page) or `advanced` (Rs 2.50 per page) |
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
python -m bench.run_report --report docs/accuracy-report.md   # the whole path, uploads included
```

The [accuracy report](docs/accuracy-report.md) uploads all 150 samples through the app with the local
reader only and compares the stored fields and the checks' findings with the truth files: 2085 of
2086 fields stored correctly (99.95%), 63 of 63 planted errors found, no clean invoice flagged. The
report lists its limits: synthetic invoices, rules tuned on them. There is a test for every GST rule
(`tests/test_validation.py`, `test_validation_db.py`, `test_rule_coverage.py`), for logins and per-client
isolation (`tests/test_auth.py`) and for the command line (`tests/test_cli.py`).

## Known limits

- **Synthetic data.** The 150 sample invoices come from this project's generator in four layouts. The
  accuracy figures describe those layouts; real suppliers' invoices will need more review and more
  Sarvam reads.
- **Tally XML** follows the Tally Prime import format but was not imported into a real Tally installation,
  and the ledger names (`Purchase`, `Input CGST` ...) are fixed.
- **Docker** files are provided but were not built on the author's machine.
- **GST rules** that depend on dates or policy are warnings, not errors; `docs/gst-rules.md` lists how
  well each was verified. Reverse charge, composition suppliers and cess are checked in a basic way.
- **One server, SQLite.** Fine for one firm's team; the login lock is kept in memory.
- **No email.** Password resets are done by an administrator.
- **Release zip:** `python release.py` (after committing) builds `dist/gst-inbox-v1.0.0.zip`.

## Project layout

```
app/            FastAPI app: models, services (GSTIN, reading, extraction, ingest), templates
generator/      synthetic invoice generator
bench/          extraction and OCR benchmarks
tests/          automated tests
samples/        the generated sample invoices and truth files
```
