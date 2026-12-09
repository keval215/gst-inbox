# GST rules behind the checks

What each check is based on, and how well that basis was verified. Researched on 9 December 2026.

**Read this first.** Most official pages (CBIC rule text, PIB, the GST Council) could not be opened
during research. The CBIC invoice-rules page (`cbic-gst.gov.in/gst-invoice-rules.html`) was read.
Everything else rests on several agreeing secondary sources (Tally, ClearTax, Zoho, Busy, Business
Standard, Business Today) and on arithmetic. Checks that depend on a date or policy are warnings, not
errors. Before relying on a rule for a client, confirm it against the current CBIC notification.

Evidence: **Official** = read on a CBIC page. **Secondary** = several agreeing commentary sources.
**Arithmetic** = needs no outside rule; the tolerance is our choice. **Law** = settled GST law that
the fetched pages did not restate.

| Check | Basis | Evidence |
|---|---|---|
| GSTIN format, state code, checksum | GSTIN structure; algorithm confirmed on published GSTINs (see `tests/test_gstin.py`) | Law |
| PAN holder type (warning) | 4th character of the PAN inside a GSTIN is one of A B C F G H J L P T | Law, not re-checked in this research |
| Billed to the client | Rule 46: the recipient's name, address and GSTIN | Official |
| Place of supply | Rule 46: place of supply with the state name for inter-state supply | Official |
| Supply type | Intra-state supply: CGST + SGST. Inter-state: IGST (CGST Act s.8, IGST Act s.7) | Law |
| CGST = SGST | Both are charged at half the rate | Law |
| Tax, line amount, lines, grand total | Quantity x rate, taxable value x rate, sums; within Rs 1 for rounding | Arithmetic |
| Reverse charge (warning) | Rule 46 requires the invoice to say whether tax is payable on reverse charge. The recipient pays the tax, so the supplier shows none | Official (the flag), Law (the rest) |
| Composition / bill of supply | A composition supplier cannot collect GST, so it issues a bill of supply and the buyer gets no input tax credit. Detected from phrases in the document text | Secondary |
| GST rate slabs (warning) | From 22 Sep 2025 the slabs are 5%, 18% and 40% (plus special rates); 12% and 28% were withdrawn. The rate follows the time of supply, but the check can only see the invoice date | Secondary |
| Cess after 1 Feb 2026 (warning) | The compensation cess on tobacco and pan masala was replaced on 1 Feb 2026 by excise duty and a health cess. The end date for other goods was not confirmed | Secondary, one source |
| Invoice number (warning) | Rule 46: letters, numbers, hyphen and slash, unique within a financial year. The 16-character limit is not on the page read, but sources agree | Official (characters), Secondary (16) |
| HSN / SAC code (warning) | Rule 46 requires the code. Digit counts are set by notification (number and date not confirmed), so only the length is checked: 4, 6 or 8 digits, and SAC codes (99...) have 6 | Official (requirement), our check |
| ITC deadline (warning) | Section 16(4): 30 November after the financial year ends, or the annual return date if earlier. Annual-return filing is unknown, so only the 30 November date is used | Secondary |
| Invoice date | Not in the future; not before GST began on 1 Jul 2017 | Law |
| Duplicates | Rule 46: the invoice number is unique within a financial year | Official |

## Not covered

- Blocked credits (Section 17(5)): needs the item and its use, not just the invoice.
- E-invoice IRN and QR code: out of scope for this project.
- Which HSN code carries which rate, and the exact HSN digit count for the supplier's turnover.
- Which supplies fall under reverse charge, and the self-invoice a recipient raises for unregistered suppliers.
- Time of supply, TDS and TCS, UTGST, credit and debit notes.

## Sources

Read:
- CBIC, GST invoice rules: https://cbic-gst.gov.in/gst-invoice-rules.html
- Business Today, tobacco tax change from 1 Feb 2026: https://www.businesstoday.in/personal-finance/tax/story/tobacco-tax-regime-from-february-1-excise-duty-health-cess-replace-gst-compensation-levy-513811-2026-01-31

Found by search, summaries only (the pages themselves refused to open):
- CBIC, Rule 46: https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule46_v1.00.html
- GST rate changes of 22 Sep 2025: https://tallysolutions.com/gst/new-gst-rate-structure/ and https://www.business-standard.com/economy/news/gst-reforms-new-rates-slab-reduction-tax-cuts-exemptions-september-22-125092200171_1.html
- Composition scheme and bill of supply: https://www.gstcouncil.gov.in/sites/default/files/e-version-gst-flyers/composition-levy-scheme.pdf and https://tallysolutions.com/gst/bill-of-supply-format-in-gst
- Input tax credit time limit: https://cleartax.in/s/section-16-4-of-cgst-act and https://busy.in/gst/gst-section-16-4-itc-time-limit-2026/
