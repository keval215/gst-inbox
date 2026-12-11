"""Every GST rule must be named in at least one test that makes it fail."""

import re
from pathlib import Path

import pytest

from app.services.review import RULE_NAMES

TESTS = Path(__file__).parent
SOURCE = "".join((TESTS / name).read_text(encoding="utf-8")
                 for name in ("test_validation.py", "test_validation_db.py", "test_validation_samples.py"))


@pytest.mark.parametrize("code", sorted(RULE_NAMES))
def test_rule_has_a_test(code):
    assert re.search(rf"""["']{code}["']""", SOURCE), f"no test names the {code} rule"
