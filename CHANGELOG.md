# Changelog

All notable changes to this project are listed here. Dates are in IST.

## [1.0.0] - 13 December 2026

First release: upload, local reading with a paid fallback, 25 GST checks, review with editing, exports,
dashboard, logins with per-client access, audit log, demo install and an accuracy report.

### Changed (13 December 2026)
- Reading accuracy on the 150 samples rose from 98.9% to 99.95% of fields (2085 of 2086), and every
  planted error is now found (63 of 63, was 62). Photos: line items 68% to 98%, GSTINs 90-96% to 100%.
  - GSTINs misread by OCR are repaired by position (a letter where a digit cannot be, and the reverse) and
    kept only if the repaired GSTIN passes its checksum, so a GSTIN that is wrong on the invoice is never
    changed.
  - Table rows are read when OCR drops the serial number or the quantity, or splits a row over three lines.
- Fewer documents go to the paid reader: 27 of 150 (was 46), all with planted errors.
- `release.py` builds `dist/gst-inbox-v1.0.0.zip` from the committed files and refuses to include `.env`,
  data or models. `/health` reports the version.
- The accuracy report states its limits: synthetic invoices, rules tuned on them.


### Added (11 December 2026)
- Logins: scrypt password hashes, signed HTTP-only session cookies, sign out, change password, a lock after
  five failed attempts, refusal of cross-site form posts, and security headers.
- Per-client isolation: staff see only the clients an administrator gave them. Invoices, documents,
  exports, the register, uploads and dashboard counts all check it; other clients answer 404.
- Administrator pages: users (add, client access, reset password, deactivate) and the audit log with
  filters. The audit log now records who did each action, including logins and failed logins.
- Upload checks beyond type and size: password-protected PDFs, page limit, image pixel limit, unreadable
  files; the type comes from the file's bytes.
- `python -m app.cli`: `seed-demo`, `create-user`, `reset-password`. `install.py` now loads the demo
  clients, the 150 sample invoices and three logins; the Docker image does so on first start.
- Accuracy report on the whole path (`docs/accuracy-report.md`, `python -m bench.run_report`): 98.9% of
  fields correct, 62 of 63 planted errors found.
- Tests: logins, isolation, upload limits, the command line, and a test that every rule is exercised.

### Added (10 December 2026)
- Review screen: every field and line item on the invoice page can be edited next to the original;
  saving re-runs the checks. Each failed check has a plain explanation and a link to its field.
- Approve (with an override for failing errors), reject with a reason, and reopen. Approved and rejected
  invoices are locked until reopened.
- Audit log of every field edit (old and new value), approval, rejection, reopening and export, shown
  as the invoice's history.
- Exports of approved invoices, per client and optionally per month: invoices CSV, Tally XML purchase
  vouchers with their ledgers, and a monthly purchase register with month subtotals (page and CSV).
- Processing dashboard: counts by status per client, unreadable documents, the checks that fail most,
  and local versus Sarvam reading.
- 25 new tests (139 in total) for editing, decisions, every export and the pages.

### Added (9 December 2026)
- GST validation at upload: 25 checks (required fields, GSTIN checksum and PAN type, billed to the client,
  place of supply, intra- vs inter-state tax type, CGST = SGST, reverse charge, composition suppliers, GST
  slabs after the 22 Sep 2025 reform, tax against line rates, line amounts, totals, round-off, cess, invoice
  number format, HSN/SAC length, dates, ITC deadline, reader confidence), each failure explained with the
  invoice's own numbers. The rules and how well each was verified are in `docs/gst-rules.md`.
- Duplicate detection within a client's financial year (same supplier GSTIN and invoice number, ignoring
  case and punctuation), plus a look-alike warning for the same date and total.
- Invoices with no failed check are **Checked**; the rest are **Query**. The inbox shows why under each
  supplier, and the invoice page has a Checks panel.
- Tests for every check and for the 150 samples: all 63 planted errors are flagged by the right check.
- Sample invoices regenerated with 5% and 18% GST rates (12% and 28% were withdrawn on 22 Sep 2025).

### Added (8 December 2026, evening)
- `install.py`: one-command setup (virtual environment, packages, OCR model download, `.env`).
- OCR engine OCRia-nano-1 (LlamaIndex, via LiteParse); `OCR_ENGINE=auto` uses it when installed.
- GSTINs misread by OCR (letter O read as zero) are still captured, so they fail the checksum
  and are re-read instead of being dropped.
- OCR and extraction benchmarks take `--engine` / `--ocr`. Results on the 150 samples are in
  `bench/accuracy_rules_tesseract.md` and `bench/accuracy_rules_ocria-nano.md`.

- Local-first reading: PDF text or CPU OCR (OCRia-nano, else Tesseract), then rules, then a
  self-check. Only doubtful documents go to Sarvam Document AI (`EXTRACTOR=auto|local|sarvam`).
  Sarvam's per-field confidence is stored; fields below 85% are marked "Check".
- `bench/run_escalation_bench.py` measures how many documents would be sent to Sarvam, without calling it.
- Batch uploads read and extract up to four files at a time.

### Changed
- Collapsible client rail (button or the [ key), remembered between visits; client monograms when collapsed.
- Inbox rows with unread or uncertain fields are tinted and say what to check; missing GST shows as "not read", not 0.00.
- Invoice page renders PDF pages as images so the document is readable beside its fields, with "Open original".
- New interface: a client rail on every page, status tabs that filter the inbox (Received,
  Checked, Approved, Rejected, Unreadable), dated status stamps, an upload summary after each
  batch, and an invoice page that keeps the document and its fields side by side.
- Upload times and stamp dates are shown in IST.

### Added (8 December 2026)
- Data model: users, clients, staff-to-client access, financial years, documents, invoices,
  line items, validation results and an append-only audit log. Every client-data table has a
  `client_id`. Money is stored in whole paise. SQLite runs in WAL mode.
- GSTIN check: format, state code and check character, with a plain-English message for each failure.
- Synthetic sample set: 150 invoices (100 PDF, 50 photo-like JPEG) in three layouts, with one
  planted error on 63 of them and a truth file for each.
- Upload of one or many files per client, with file-type detection from content, a size limit
  and de-duplication of identical files.
- Text reading: PDF text layer read directly; scans and photos sent to Tesseract OCR.
- Rule-based field extraction from PDF text or OCR text.
- Inbox page per client and an invoice page showing the document beside its extracted fields.
- `/health` status endpoint, Dockerfile with Tesseract, docker-compose file.
- Benchmarks for field-level extraction accuracy and OCR speed.
