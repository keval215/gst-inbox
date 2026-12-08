# Extraction accuracy (rules, OCR: tesseract)

| Field | image (n=50) | pdf (n=100) |
|---|---|---|
| supplier_name | 38.0% | 100.0% |
| supplier_gstin | 50.0% | 100.0% |
| buyer_name | 56.0% | 100.0% |
| buyer_gstin | 34.0% | 100.0% |
| invoice_number | 86.0% | 100.0% |
| place_of_supply | 98.0% | 100.0% |
| invoice_date | 96.0% | 100.0% |
| taxable_value | 84.0% | 100.0% |
| cgst | 100.0% | 100.0% |
| sgst | 100.0% | 100.0% |
| igst | 86.0% | 100.0% |
| round_off | 90.0% | 100.0% |
| total | 96.0% | 100.0% |
| line_items | 80.0% | 100.0% |

Overall: 1947/2100 fields correct (92.7%).
Average time per image: 0.43 s.
Average time per pdf: 0.00 s.

## Misses

- S002 supplier_name: expected 'Brahmaputra Tea Exports', got 'Brahmaputra Tea Exports |'
- S002 buyer_name: expected 'Kaveri Hardware Mart Pvt Ltd', got 'Invoice Details'
- S002 taxable_value: expected '561214.33', got None
- S002 line_items: expected [{'description': 'A4 copier paper 75 GSM (ream)', 'hsn_sac': '4802', 'quantity': 50, 'unit_price': '255.06', 'taxable_value': '12753.00', 'gst_rate': 12.0}, {'description': 'Printing of brochures (per 100)', 'hsn_sac': '998912', 'quantity': 25, 'unit_price': '1440.06', 'taxable_value': '36001.50', 'gst_rate': 18.0}, {'description': 'LED panel light 18W', 'hsn_sac': '9405', 'quantity': 12, 'unit_price': '517.34', 'taxable_value': '6208.08', 'gst_rate': 12.0}, {'description': 'Software support, monthly', 'hsn_sac': '998314', 'quantity': 25, 'unit_price': '20250.07', 'taxable_value': '506251.75', 'gst_rate': 18.0}], got [ExtractedLine(description='A4 copier paper 75 GSM (ream)', hsn_sac='4802', quantity=50.0, unit_price=255.06, taxable_value=12753.0, gst_rate=12.0), ExtractedLine(description='Printing of brochures (per 100)', hsn_sac='998912', quantity=25.0, unit_price=1440.06, taxable_value=36001.5, gst_rate=18.0), ExtractedLine(description='LED panel light 18W', hsn_sac='9405', quantity=12.0, unit_price=517.34, taxable_value=6208.08, gst_rate=12.0)]
- S007 supplier_gstin: expected '32KGMFM5696L1Z0', got '32KGMFM5696L120'
- S007 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S010 supplier_gstin: expected '09OEUPY9460J1ZU', got '24TTRFS9380R1ZD'
- S010 buyer_name: expected 'Sabarmati Textiles LLP', got '| Invoice Details'
- S010 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S010 line_items: expected [{'description': 'Jute sacking bag', 'hsn_sac': '6305', 'quantity': 20, 'unit_price': '55.45', 'taxable_value': '1109.00', 'gst_rate': 5.0}, {'description': 'Assam CTC tea (per kg)', 'hsn_sac': '0902', 'quantity': 100, 'unit_price': '229.56', 'taxable_value': '22956.00', 'gst_rate': 5.0}, {'description': 'PVC granules (per kg)', 'hsn_sac': '3904', 'quantity': 100, 'unit_price': '125.65', 'taxable_value': '12565.00', 'gst_rate': 18.0}, {'description': 'Printing of brochures (per 100)', 'hsn_sac': '998912', 'quantity': 25, 'unit_price': '1229.74', 'taxable_value': '30743.50', 'gst_rate': 18.0}], got [ExtractedLine(description='Jute sacking bag', hsn_sac='6305', quantity=20.0, unit_price=55.45, taxable_value=1109.0, gst_rate=5.0), ExtractedLine(description='PVC granules (per kg)', hsn_sac='3904', quantity=100.0, unit_price=125.65, taxable_value=12565.0, gst_rate=18.0), ExtractedLine(description='Printing of brochures (per 100)', hsn_sac='998912', quantity=25.0, unit_price=1229.74, taxable_value=30743.5, gst_rate=18.0)]
- S012 supplier_gstin: expected '36CMSPG8166D1ZO', got '36CMSPG8166D1Z0'
- S012 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S012 line_items: expected [{'description': 'PVC granules (per kg)', 'hsn_sac': '3904', 'quantity': 50, 'unit_price': '108.98', 'taxable_value': '5449.00', 'gst_rate': 18.0}, {'description': 'Cordless drill 18V', 'hsn_sac': '8467', 'quantity': 2, 'unit_price': '7899.91', 'taxable_value': '15799.82', 'gst_rate': 18.0}, {'description': 'Printing of brochures (per 100)', 'hsn_sac': '998912', 'quantity': 25, 'unit_price': '1171.30', 'taxable_value': '29282.50', 'gst_rate': 18.0}], got [ExtractedLine(description='PVC granules (per kg)', hsn_sac='3904', quantity=50.0, unit_price=108.98, taxable_value=5449.0, gst_rate=18.0), ExtractedLine(description='Cordless drill 18V', hsn_sac='8467', quantity=2.0, unit_price=7899.91, taxable_value=15799.82, gst_rate=18.0)]
- S017 supplier_gstin: expected '18QINPB7851Q1Z1', got '18QINPB7851Q121'
- S017 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S017 invoice_number: expected 'BTE/26-27/0279', got 'BTE/26'
- S017 invoice_date: expected '2026-05-11', got None
- S017 igst: expected '6616.90', got None
- S017 round_off: expected '-0.37', got None
- S018 supplier_name: expected 'Coromandel Fasteners', got 'Coromandel Fasteners |'
- S018 buyer_name: expected 'Kaveri Hardware Mart Pvt Ltd', got 'Invoice Details'
- S022 supplier_name: expected 'Kaveri Logistics', got '|'
- S022 buyer_name: expected 'Kaveri Hardware Mart Pvt Ltd', got '| | Invoice Details |'
- S023 supplier_name: expected 'Western Ghats Printing Press', got '|'
- S023 buyer_name: expected 'Deccan Office Supplies', got '[ Invoice Details |'
- S023 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S029 supplier_name: expected 'Kaveri Logistics', got 'Kaveri Logistics |'
- S029 buyer_name: expected 'Kaveri Hardware Mart Pvt Ltd', got 'Invoice Details'
- S029 line_items: expected [{'description': 'Caustic soda flakes (per kg)', 'hsn_sac': '2815', 'quantity': 10, 'unit_price': '52.24', 'taxable_value': '522.40', 'gst_rate': 18.0}, {'description': 'Hex bolt M10 x 50 (box of 100)', 'hsn_sac': '7318', 'quantity': 1, 'unit_price': '971.12', 'taxable_value': '971.12', 'gst_rate': 18.0}, {'description': 'Cordless drill 18V', 'hsn_sac': '8467', 'quantity': 2, 'unit_price': '4914.15', 'taxable_value': '9828.30', 'gst_rate': 18.0}], got [ExtractedLine(description='Caustic soda flakes (per kg)', hsn_sac='2815', quantity=10.0, unit_price=52.24, taxable_value=522.4, gst_rate=18.0), ExtractedLine(description='Hex bolt M10 x 50 (box of 100)', hsn_sac='7318', quantity=1.0, unit_price=971.12, taxable_value=971.12, gst_rate=18.0)]
- S032 supplier_name: expected 'Yamuna Paper Mills', got 'Yamuna Paper Mills Invoice No.: YPM/26-27/0255'
- S032 supplier_gstin: expected '09OEUPY9460J1ZU', got '24TTRFS9380R1ZD'
- S032 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S033 supplier_name: expected 'Hooghly Jute Products', got '|'
- S033 buyer_name: expected 'Sabarmati Textiles LLP', got '| Invoice Details |'
- S033 igst: expected '26447.82', got None
- S039 supplier_name: expected 'Brahmaputra Tea Exports', got ')'
- S039 supplier_gstin: expected '18QINPB7851Q1Z1', got None
- S039 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S039 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S039 taxable_value: expected '198549.56', got 798549.56
- S039 line_items: expected [{'description': 'LED panel light 18W', 'hsn_sac': '9405', 'quantity': 10, 'unit_price': '777.89', 'taxable_value': '7778.90', 'gst_rate': 12.0}, {'description': 'Cordless drill 18V', 'hsn_sac': '8467', 'quantity': 25, 'unit_price': '7580.35', 'taxable_value': '189508.75', 'gst_rate': 18.0}, {'description': 'Printing of brochures (per 100)', 'hsn_sac': '998912', 'quantity': 1, 'unit_price': '1261.91', 'taxable_value': '1261.91', 'gst_rate': 18.0}], got [ExtractedLine(description='LED panel light 18W', hsn_sac='9405', quantity=10.0, unit_price=777.89, taxable_value=7778.9, gst_rate=12.0), ExtractedLine(description='Cordless drill 18V', hsn_sac='8467', quantity=25.0, unit_price=7580.35, taxable_value=189508.75, gst_rate=18.0)]
- S042 taxable_value: expected '389286.63', got None
- S042 round_off: expected '-0.12', got None
- S043 supplier_gstin: expected '09OEUPY9460J1ZU', got '29DKQPK1681H12M'
- S043 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S045 supplier_name: expected 'Golconda IT Services', got '|'
- S045 buyer_name: expected 'Deccan Office Supplies', got '| | Invoice Details |'
- S045 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S045 taxable_value: expected '11572.09', got None
- S045 igst: expected '2082.98', got None
- S045 round_off: expected '-0.07', got 0.07
- S045 total: expected '13655.00', got 143655.0
- S046 supplier_name: expected 'Aravalli Cement Traders', got 'Aravalli Cement Traders |'
- S046 supplier_gstin: expected '08NQZPA8045M1ZQ', got None
- S046 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S046 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S050 supplier_name: expected 'Brahmaputra Tea Exports', got 'Brahmaputra Tea Exports Invoice No.: BTE/26-27/0296'
- S051 supplier_gstin: expected '07DUWFI7690W1ZH', got '24TTRFS9380R12D'
- S051 buyer_name: expected 'Sabarmati Textiles LLP', got 'Sabarmati Textiles Lup'
- S051 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S055 supplier_name: expected 'Golconda IT Services', got '|'
- S055 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S055 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S055 igst: expected '62.75', got None
- S066 supplier_name: expected 'Brahmaputra Tea Exports', got 'Brahmaputra Tea Exports Invoice No.: BTE/26-27/0306'
- S070 supplier_name: expected 'Kaveri Logistics', got 'Kaveri Logistics Invoice No.: KL/26-27/0148'
- S072 supplier_gstin: expected '09OEUPY9460J1ZU', got '24TTRFS9380R12D'
- S072 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S072 line_items: expected [{'description': 'Office chair, mesh back', 'hsn_sac': '9401', 'quantity': 1, 'unit_price': '4109.35', 'taxable_value': '4109.35', 'gst_rate': 18.0}, {'description': 'Cordless drill 18V', 'hsn_sac': '8467', 'quantity': 50, 'unit_price': '6304.63', 'taxable_value': '315231.50', 'gst_rate': 18.0}], got [ExtractedLine(description='Cordless drill 18V', hsn_sac='8467', quantity=50.0, unit_price=6304.63, taxable_value=315231.5, gst_rate=18.0)]
- S078 supplier_gstin: expected '09OEUPY9460J1ZU', got None
- S078 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S079 supplier_name: expected 'Tungabhadra Tools', got 'Tungabhadra Tools Invoice No.: TT/26-27/0278'
- S079 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S079 invoice_date: expected '2026-07-18', got None
- S086 supplier_gstin: expected '18QINPB7851Q1Z1', got '29DKQPK1681H1ZM'
- S086 buyer_name: expected 'Kaveri Hardware Mart Pvt Ltd', got 'Invoice Details'
- S086 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S087 supplier_name: expected 'Sahyadri Steel Works', got '|'
- S087 supplier_gstin: expected '27HATCS1814J1ZR', got None
- S087 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S087 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S087 line_items: expected [{'description': 'PVC granules (per kg)', 'hsn_sac': '3904', 'quantity': 5, 'unit_price': '127.82', 'taxable_value': '639.10', 'gst_rate': 18.0}], got []
- S088 supplier_gstin: expected '29TNPCK7898H1Z5', got '29TNPCK7898H125'
- S088 buyer_name: expected 'Deccan Office Supplies', got '| Invoice Details'
- S088 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S088 invoice_number: expected 'KL/26-27/0115', got 'KL/26-27/01'
- S093 supplier_name: expected 'Sahyadri Steel Works', got 'Sahyadri Steel Works Invoice No.: SSW/26-27/0066'
- S093 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S093 igst: expected '66288.82', got None
- S094 supplier_name: expected 'Indus Office Furniture', got 'CO _________..._ eeeeeeeeeeeeeeeee'
- S094 supplier_gstin: expected '07DUWFI7690W1ZH', got '29DKQPK1681H1ZM'
- S094 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S094 invoice_number: expected 'IOF/26-27/0074', got '1OF/26-27/0074'
- S097 supplier_gstin: expected '09OEUPY9460J1ZU', got '29DKQPK1681H12M'
- S097 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S097 taxable_value: expected '1542867.60', got None
- S097 total: expected '1734367.00', got None
- S098 supplier_name: expected 'Golconda IT Services', got 'Golconda IT Services Invoice No.: GI$/26-27/0198'
- S098 supplier_gstin: expected '36CMSPG8166D1ZO', got '36CMSPG8166D1Z0'
- S098 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S098 invoice_number: expected 'GIS/26-27/0198', got 'GI'
- S102 supplier_gstin: expected '19QZAPH3678Y1ZR', got None
- S102 buyer_name: expected 'Deccan Office Supplies', got None
- S102 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S102 invoice_number: expected 'HJP/26-27/0305', got 'HJP/26'
- S102 place_of_supply: expected '27', got None
- S102 taxable_value: expected '74088.34', got None
- S102 igst: expected '13105.90', got None
- S102 round_off: expected '-0.24', got None
- S107 supplier_name: expected 'Brahmaputra Tea Exports', got 'I <_$ OOO'
- S110 buyer_name: expected 'Sabarmati Textiles LLP', got '| Invoice Details |'
- S110 taxable_value: expected '24214.44', got None
- S110 round_off: expected '-0.49', got 0.49
- S112 supplier_name: expected 'Saurashtra Chemicals', got 'Saurashtra Chemicals Invoice No.: SC/26-27/0140'
- S113 supplier_name: expected 'Indus Office Furniture', got 'Indus Office Furniture Invoice No.: |OF/26-27/0086'
- S113 supplier_gstin: expected '07DUWFI7690W1ZH', got '24TTRFS9380R1ZD'
- S113 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S113 invoice_number: expected 'IOF/26-27/0086', got None
- S114 supplier_name: expected 'Malabar Electricals', got 'Malabar Electricals Invoice No.: ME/26-27/0301'
- S119 supplier_name: expected 'Saurashtra Chemicals', got 'Saurashtra Chemicals Invoice No.: SC/26-27/0146'
- S123 supplier_name: expected 'Aravalli Cement Traders', got 'Aravalli Cement Traders |'
- S123 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S123 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S129 supplier_gstin: expected '09OEUPY9460J1ZU', got None
- S129 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S131 supplier_name: expected 'Western Ghats Printing Press', got '|'
- S131 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S131 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S131 line_items: expected [{'description': 'Caustic soda flakes (per kg)', 'hsn_sac': '2815', 'quantity': 12, 'unit_price': '49.67', 'taxable_value': '596.04', 'gst_rate': 18.0}, {'description': 'Portland cement 53 grade (bag)', 'hsn_sac': '2523', 'quantity': 5, 'unit_price': '423.67', 'taxable_value': '2118.35', 'gst_rate': 28.0}, {'description': 'A4 copier paper 75 GSM (ream)', 'hsn_sac': '4802', 'quantity': 5, 'unit_price': '302.02', 'taxable_value': '1510.10', 'gst_rate': 12.0}, {'description': 'PVC granules (per kg)', 'hsn_sac': '3904', 'quantity': 25, 'unit_price': '132.30', 'taxable_value': '3307.50', 'gst_rate': 18.0}, {'description': 'Corrugated carton 5-ply', 'hsn_sac': '4819', 'quantity': 1, 'unit_price': '38.03', 'taxable_value': '38.03', 'gst_rate': 12.0}], got [ExtractedLine(description='Caustic soda flakes (per kg)', hsn_sac='2815', quantity=12.0, unit_price=49.67, taxable_value=596.04, gst_rate=18.0), ExtractedLine(description='Portland cement 53 grade (bag)', hsn_sac='2523', quantity=5.0, unit_price=423.67, taxable_value=2118.35, gst_rate=28.0), ExtractedLine(description='A4 copier Paper 75 GSM (ream)', hsn_sac='4802', quantity=5.0, unit_price=302.02, taxable_value=1510.1, gst_rate=12.0), ExtractedLine(description='Corrugated carton 5-ply', hsn_sac='4819', quantity=1.0, unit_price=38.03, taxable_value=38.03, gst_rate=12.0)]
- S133 supplier_name: expected 'Saurashtra Chemicals', got '|'
- S133 buyer_name: expected 'Sabarmati Textiles LLP', got 'Invoice Details'
- S133 line_items: expected [{'description': 'LED panel light 18W', 'hsn_sac': '9405', 'quantity': 50, 'unit_price': '537.37', 'taxable_value': '26868.50', 'gst_rate': 12.0}, {'description': 'MS steel rod 12 mm', 'hsn_sac': '7214', 'quantity': 50, 'unit_price': '6060.52', 'taxable_value': '303026.00', 'gst_rate': 18.0}, {'description': 'Corrugated carton 5-ply', 'hsn_sac': '4819', 'quantity': 25, 'unit_price': '25.82', 'taxable_value': '645.50', 'gst_rate': 12.0}, {'description': 'Copper wire 2.5 sq mm (90 m coil)', 'hsn_sac': '8544', 'quantity': 2, 'unit_price': '2684.49', 'taxable_value': '5368.98', 'gst_rate': 18.0}, {'description': 'Assam CTC tea (per kg)', 'hsn_sac': '0902', 'quantity': 1, 'unit_price': '288.97', 'taxable_value': '288.97', 'gst_rate': 5.0}], got [ExtractedLine(description='LED panel light 18W', hsn_sac='9405', quantity=50.0, unit_price=537.37, taxable_value=26868.5, gst_rate=12.0), ExtractedLine(description='MS steel rod 12 mm', hsn_sac='7214', quantity=50.0, unit_price=6060.52, taxable_value=303026.0, gst_rate=18.0), ExtractedLine(description='Corrugated carton 5-ply', hsn_sac='4819', quantity=25.0, unit_price=25.82, taxable_value=645.5, gst_rate=12.0), ExtractedLine(description='Assam CTC tea (per kg)', hsn_sac='0902', quantity=1.0, unit_price=288.97, taxable_value=288.97, gst_rate=5.0)]
- S137 supplier_gstin: expected '18QINPB7851Q1Z1', got '29DKQPK1681H12M'
- S137 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S137 taxable_value: expected '189173.63', got None
- S137 line_items: expected [{'description': 'Goods transport service', 'hsn_sac': '996511', 'quantity': 25, 'unit_price': '7294.50', 'taxable_value': '182362.50', 'gst_rate': 12.0}, {'description': 'Office chair, mesh back', 'hsn_sac': '9401', 'quantity': 1, 'unit_price': '3548.39', 'taxable_value': '3548.39', 'gst_rate': 18.0}, {'description': 'Portland cement 53 grade (bag)', 'hsn_sac': '2523', 'quantity': 5, 'unit_price': '436.92', 'taxable_value': '2184.60', 'gst_rate': 28.0}, {'description': 'Jute sacking bag', 'hsn_sac': '6305', 'quantity': 12, 'unit_price': '39.82', 'taxable_value': '477.84', 'gst_rate': 5.0}, {'description': 'Assam CTC tea (per kg)', 'hsn_sac': '0902', 'quantity': 2, 'unit_price': '300.15', 'taxable_value': '600.30', 'gst_rate': 5.0}], got [ExtractedLine(description='Office chair, mesh back', hsn_sac='9401', quantity=1.0, unit_price=3548.39, taxable_value=3548.39, gst_rate=18.0), ExtractedLine(description='Portland cement 53 grade (bag)', hsn_sac='2523', quantity=5.0, unit_price=436.92, taxable_value=2184.6, gst_rate=28.0), ExtractedLine(description='Jute sacking bag', hsn_sac='6305', quantity=12.0, unit_price=39.82, taxable_value=477.84, gst_rate=5.0), ExtractedLine(description='Assam CTC tea (per kg)', hsn_sac='0902', quantity=2.0, unit_price=300.15, taxable_value=600.3, gst_rate=5.0)]
- S139 supplier_name: expected 'Yamuna Paper Mills', got '|'
- S139 supplier_gstin: expected '09OEUPY9460J1ZU', got None
- S139 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details'
- S139 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S139 igst: expected '237717.31', got None
- S140 supplier_name: expected 'Indus Office Furniture', got 'Indus Office Furniture Invoice No.: |OF/26-27/0093'
- S140 supplier_gstin: expected '07DUWFI7690W1ZH', got '24TTRFS9380R1ZD'
- S140 buyer_gstin: expected '24TTRFS9380R1ZD', got None
- S140 invoice_number: expected 'IOF/26-27/0093', got None
- S143 supplier_name: expected 'Yamuna Paper Mills', got 'Yamuna Paper Mills Invoice No.: YPM/26-27/0305'
- S143 supplier_gstin: expected '09OEUPY9460J1ZU', got None
- S143 buyer_gstin: expected '27XYYFD9609O1ZB', got None
- S146 supplier_name: expected 'Coromandel Fasteners', got 'Coromandel Fasteners Invoice No.: CF/26-27/0263'
- S146 buyer_gstin: expected '29DKQPK1681H1ZM', got None
- S149 supplier_gstin: expected '09OEUPY9460J1ZU', got None
- S149 buyer_name: expected 'Deccan Office Supplies', got 'Invoice Details |'
- S149 buyer_gstin: expected '27XYYFD9609O1ZB', got None
