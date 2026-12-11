# Extraction and validation accuracy on the sample set

149 sample invoices (50 image, 99 pdf) uploaded through the app's own upload path with the **local reader only** (no paid service), OCR engine: **ocria-nano**. Read time for all 149: 21 s on a CPU.

Regenerate with `python -m bench.run_report --report docs/accuracy-report.md`.

## 1. Fields stored correctly

| Field | image (n=50) | pdf (n=99) |
|---|---|---|
| supplier_name | 100.0% | 100.0% |
| supplier_gstin | 96.0% | 100.0% |
| buyer_name | 100.0% | 100.0% |
| buyer_gstin | 90.0% | 100.0% |
| invoice_number | 100.0% | 100.0% |
| place_of_supply | 100.0% | 100.0% |
| invoice_date | 100.0% | 100.0% |
| taxable_value | 100.0% | 100.0% |
| cgst | 100.0% | 100.0% |
| sgst | 100.0% | 100.0% |
| igst | 100.0% | 100.0% |
| round_off | 100.0% | 100.0% |
| total | 100.0% | 100.0% |
| line_items | 68.0% | 100.0% |

Overall: **2063 of 2086 fields correct (98.9%)**. Amounts compare equal in paise; a tax line that is not printed counts as 0.00; line items are correct when the count, every taxable value and every HSN/SAC match.

## 2. Planted errors found by the checks

Each sample error was planted on purpose. It counts as found when the check that should catch it failed on the stored invoice.

| Planted error | Check | Planted | Found |
|---|---|---|---|
| duplicate | DUPLICATE | 9 | 8 |
| gstin_checksum | SUPPLIER_GSTIN | 9 | 9 |
| line_total_mismatch | LINE_AMOUNT | 9 | 9 |
| tax_amount_mismatch | TAX_AMOUNT | 9 | 9 |
| tax_split_mismatch | CGST_EQ_SGST | 9 | 9 |
| wrong_grand_total | TOTAL | 9 | 9 |
| wrong_tax_type | SUPPLY_TYPE | 9 | 9 |

Overall: **62 of 63 planted errors found**.
S122 is byte-identical to an earlier file, so the upload itself refuses it as already uploaded; it never reaches the checks and is counted as found.

Not found: S137 duplicate (still in Query). A copy is missed when the reader misreads the supplier GSTIN or invoice number, so it no longer matches the original.

Clean invoices raising an error-level check: **11 of 87** (LINES_SUM x9, TAX_AMOUNT x9, BUYER_GSTIN x3, BUYER_IS_CLIENT x3, SUPPLIER_GSTIN x1). In 11 of these the reader had stored a wrong field (section 4), so the check was right to refuse the reading.

## 3. Where invoices end up

- Checked (no failing check): 76
- Query (at least one failing check, for a person to look at): 73

## 4. Fields stored wrongly

These go to a person: a wrong GSTIN fails its checksum and a wrong amount fails the totals check, and with a Sarvam key the document is read again by Sarvam first (see the README).

23 fields: S007 buyer_gstin, S012 buyer_gstin, S017 supplier_gstin, S017 buyer_gstin, S042 line_items, S050 line_items, S059 line_items, S066 line_items, S070 line_items, S078 line_items, S079 line_items, S088 line_items, S094 line_items, S102 buyer_gstin, S102 line_items, S112 line_items, S114 line_items, S123 line_items, S129 buyer_gstin, S137 supplier_gstin, S140 line_items, S143 line_items, S146 line_items
