"""GSTIN checks: 2-digit state code, 10-character PAN, entity number, "Z", check character."""

import re
from dataclasses import dataclass

CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

STATE_CODES: dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
    "99": "Centre Jurisdiction",
}


def checksum_char(first14: str) -> str:
    """Check character for the first 14 characters of a GSTIN.

    Weights alternate 1, 2; each product adds quotient + remainder by 36; the check
    character brings the total to a multiple of 36.
    """
    if len(first14) != 14:
        raise ValueError("Need exactly 14 characters to compute a GSTIN checksum")
    total = 0
    for i, ch in enumerate(first14.upper()):
        value = CHARSET.index(ch)
        product = value * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


@dataclass(frozen=True)
class GstinCheck:
    ok: bool
    code: str  # "ok", "empty", "format", "state_code", "checksum"
    message: str


def check_gstin(gstin: str | None) -> GstinCheck:
    """Check format, state code and checksum, in that order, with a plain message."""
    if not gstin:
        return GstinCheck(False, "empty", "GSTIN is missing.")
    value = gstin.strip().upper()
    if len(value) != 15:
        return GstinCheck(False, "format", f"GSTIN {value} has {len(value)} characters; it must have 15.")
    if not GSTIN_PATTERN.match(value):
        return GstinCheck(
            False,
            "format",
            f"GSTIN {value} does not follow the pattern: 2-digit state code, 10-character PAN, "
            "entity number, 'Z', check character.",
        )
    if value[:2] not in STATE_CODES:
        return GstinCheck(False, "state_code", f"GSTIN {value} starts with {value[:2]}, which is not a GST state code.")
    expected = checksum_char(value[:14])
    if value[14] != expected:
        return GstinCheck(
            False,
            "checksum",
            f"GSTIN {value} fails the checksum: the last character should be {expected}, not {value[14]}. "
            "One of the characters is probably mistyped.",
        )
    return GstinCheck(True, "ok", f"GSTIN {value} is valid.")


def is_valid_gstin(gstin: str | None) -> bool:
    return check_gstin(gstin).ok


def make_gstin(state_code: str, pan: str, entity: str = "1") -> str:
    """Build a valid GSTIN from its parts."""
    first14 = f"{state_code}{pan.upper()}{entity}Z"
    return first14 + checksum_char(first14)
