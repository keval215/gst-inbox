# Extraction and validation accuracy on the sample set

149 sample invoices (50 image, 99 pdf) uploaded through the app's own upload path with the **local reader only** (no paid service), OCR engine: **ocria-nano**. Read time for all 149: 24 s on a CPU.

Regenerate with `python -m bench.run_report --report docs/accuracy-report.md`.

## 1. Fields stored correctly

| Field | image (n=50) | pdf (n=99) |
|---|---|---|
| supplier_name | 100.0% | 100.0% |
| supplier_gstin | 100.0% | 100.0% |
| buyer_name | 100.0% | 100.0% |
| buyer_gstin | 100.0% | 100.0% |
| invoice_number | 100.0% | 100.0% |
| place_of_supply | 100.0% | 100.0% |
| invoice_date | 100.0% | 100.0% |
| taxable_value | 100.0% | 100.0% |
| cgst | 100.0% | 100.0% |
| sgst | 100.0% | 100.0% |
| igst | 100.0% | 100.0% |
| round_off | 100.0% | 100.0% |
| total | 100.0% | 100.0% |
| line_items | 98.0% | 100.0% |

Overall: **2085 of 2086 fields correct (100.0%)**. Amounts compare equal in paise; a tax line that is not printed counts as 0.00; line items are correct when the count, every taxable value and every HSN/SAC match.

## 2. Planted errors found by the checks

Each sample error was planted on purpose. It counts as found when the check that should catch it failed on the stored invoice.

| Planted error | Check | Planted | Found |
|---|---|---|---|
| duplicate | DUPLICATE | 9 | 9 |
| gstin_checksum | SUPPLIER_GSTIN | 9 | 9 |
| line_total_mismatch | LINE_AMOUNT | 9 | 9 |
| tax_amount_mismatch | TAX_AMOUNT | 9 | 9 |
| tax_split_mismatch | CGST_EQ_SGST | 9 | 9 |
| wrong_grand_total | TOTAL | 9 | 9 |
| wrong_tax_type | SUPPLY_TYPE | 9 | 9 |

Overall: **63 of 63 planted errors found**.
S122 is byte-identical to an earlier file, so the upload itself refuses it as already uploaded; it never reaches the checks and is counted as found.

Clean invoices raising an error-level check: **0 of 87**.

## 3. Where invoices end up

- Checked (no failing check): 87
- Query (at least one failing check, for a person to look at): 62

## 4. Fields stored wrongly

These go to a person: a wrong GSTIN fails its checksum and a wrong amount fails the totals check, and with a Sarvam key the document is read again by Sarvam first (see the README).

1 fields: S050 line_items
