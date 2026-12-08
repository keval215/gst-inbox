import pytest

from app.services.gstin import check_gstin, checksum_char, is_valid_gstin, make_gstin

# Published examples whose check character is known to be correct.
KNOWN_VALID = [
    "27AAPFU0939F1ZV",
    "29AAGCB7383J1Z4",
]


@pytest.mark.parametrize("gstin", KNOWN_VALID)
def test_known_valid_gstins_pass(gstin):
    result = check_gstin(gstin)
    assert result.ok, result.message
    assert result.code == "ok"


def test_lowercase_and_spaces_are_accepted():
    assert is_valid_gstin(" 27aapfu0939f1zv ")


def test_make_gstin_round_trips():
    gstin = make_gstin("24", "ABCDE1234F", "2")
    assert len(gstin) == 15
    assert is_valid_gstin(gstin)


def test_wrong_check_character_is_reported():
    bad = "27AAPFU0939F1ZW"  # correct last character is V
    result = check_gstin(bad)
    assert not result.ok
    assert result.code == "checksum"
    assert "should be V" in result.message


def test_single_typo_in_pan_breaks_checksum():
    good = "27AAPFU0939F1ZV"
    typo = good[:7] + "8" + good[8:]  # 0939 -> 0839
    assert check_gstin(typo).code == "checksum"


@pytest.mark.parametrize(
    "gstin",
    [
        "27AAPFU0939F1Z",  # 14 characters
        "27AAPFU0939F1ZVX",  # 16 characters
        "2AAAPFU0939F1ZV",  # letter in state code
        "27AAPF10939F1ZV",  # digit inside the PAN letters
        "27AAPFU0939F0ZV",  # entity number 0 is not allowed
        "27AAPFU0939F1YV",  # 14th character must be Z
    ],
)
def test_format_errors(gstin):
    result = check_gstin(gstin)
    assert not result.ok
    assert result.code == "format"


def test_unknown_state_code():
    first14 = "28AAPFU0939F1Z"  # 28 was old Andhra Pradesh, no longer issued
    result = check_gstin(first14 + checksum_char(first14))
    assert result.code == "state_code"


def test_missing_gstin():
    assert check_gstin(None).code == "empty"
    assert check_gstin("").code == "empty"


def test_checksum_needs_14_characters():
    with pytest.raises(ValueError):
        checksum_char("27AAPFU0939F1")
