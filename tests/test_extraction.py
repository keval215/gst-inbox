import pytest

from app.services.extraction import RuleExtractor, repair_gstin
from app.services.gstin import check_gstin, make_gstin

GOOD = make_gstin("27", "XYYFD9609O")  # a letter O sits at position 11


@pytest.mark.parametrize("misread", [
    GOOD[:11] + "0" + GOOD[12:],      # the letter O read as zero
    GOOD[:11] + "O" + GOOD[12:],      # already right
])
def test_ocr_confusions_in_a_gstin_are_repaired_by_position(misread):
    assert check_gstin(GOOD).ok
    assert repair_gstin(misread) == GOOD


def test_a_digit_read_as_a_letter_and_a_z_read_as_two_are_repaired():
    other = make_gstin("18", "QINPB7851Q")
    assert check_gstin(other).ok and other[13] == "Z"
    assert repair_gstin(other[:13] + "2" + other[14:]) == other


def test_a_gstin_that_is_wrong_on_the_invoice_is_never_changed():
    planted = GOOD[:14] + ("A" if GOOD[14] != "A" else "B")
    assert not check_gstin(planted).ok
    assert repair_gstin(planted) == planted


def test_a_repair_that_still_fails_the_checksum_is_dropped():
    broken = GOOD[:11] + "0" + GOOD[12:14] + ("A" if GOOD[14] != "A" else "B")
    assert repair_gstin(broken) == broken


def test_none_and_wrong_lengths_pass_through():
    assert repair_gstin(None) is None and repair_gstin("123") == "123"


HEADER = "Shop\nGSTIN 27XYYFD9609O1ZB\n"


def lines(text):
    return RuleExtractor().read_fields(HEADER + text).line_items


def test_a_row_with_all_columns():
    row = lines("1   Steel rod   7214   10   100.00   18%   1,000.00")[0]
    assert (row.description, row.hsn_sac, row.quantity, row.taxable_value) == ("Steel rod", "7214", 10, 1000.0)


def test_a_row_whose_serial_number_was_not_read():
    row = lines("Steel rod   7214   10   100.00   18%   1,000.00")[0]
    assert row.description == "Steel rod" and row.taxable_value == 1000.0


def test_a_row_whose_quantity_was_not_read():
    row = lines("1   Jute bag   6305   41.96   5%   41.96")[0]
    assert row.quantity is None and row.unit_price == 41.96 and row.taxable_value == 41.96


def test_a_row_split_over_two_lines_with_the_serial_on_the_second():
    rows = lines("Hex bolt M10 (box)    7318    1\n2     873.97   18%   873.97")
    assert len(rows) == 1 and rows[0].hsn_sac == "7318" and rows[0].quantity == 1 and rows[0].taxable_value == 873.97


def test_headings_and_totals_are_not_rows():
    assert lines("No Particulars   HSN   Qty   Rate   GST%   Value\nTaxable Value   915.93\nIGST   159.41") == []
