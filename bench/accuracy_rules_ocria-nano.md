# Extraction accuracy (rules, OCR: ocria-nano)

| Field | image (n=50) | pdf (n=100) |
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

Overall: 2099/2100 fields correct (100.0%).
Average time per image: 0.84 s.
Average time per pdf: 0.00 s.

## Misses

- S050 line_items: expected [{'description': 'MS steel rod 12 mm', 'hsn_sac': '7214', 'quantity': 20, 'unit_price': '7046.40', 'taxable_value': '140928.00', 'gst_rate': 18.0}, {'description': 'Caustic soda flakes (per kg)', 'hsn_sac': '2815', 'quantity': 1, 'unit_price': '51.93', 'taxable_value': '51.93', 'gst_rate': 18.0}, {'description': 'A4 copier paper 75 GSM (ream)', 'hsn_sac': '4802', 'quantity': 100, 'unit_price': '268.62', 'taxable_value': '26862.00', 'gst_rate': 5.0}, {'description': 'Office chair, mesh back', 'hsn_sac': '9401', 'quantity': 2, 'unit_price': '6035.13', 'taxable_value': '12070.26', 'gst_rate': 18.0}, {'description': 'LED panel light 18W', 'hsn_sac': '9405', 'quantity': 100, 'unit_price': '733.33', 'taxable_value': '73333.00', 'gst_rate': 5.0}], got [ExtractedLine(description='MS steel rod 12 mm', hsn_sac='7214', quantity=20.0, unit_price=7046.4, taxable_value=140928.0, gst_rate=18.0), ExtractedLine(description='Caustic soda flakes (per kg)', hsn_sac='2815', quantity=1.0, unit_price=51.93, taxable_value=51.93, gst_rate=18.0), ExtractedLine(description='LED panel light 18W', hsn_sac='9405', quantity=100.0, unit_price=733.33, taxable_value=12070.26, gst_rate=18.0)]
