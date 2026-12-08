"""Convert between rupee amounts and whole paise without float errors."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def to_paise(value: str | int | float | Decimal | None) -> int | None:
    """Rupees to paise."""
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace("₹", "").replace("Rs.", "").strip()
        if not cleaned:
            return None
        value = cleaned
    try:
        rupees = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"Not an amount: {value!r}") from exc
    return int((rupees * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_rupees(paise: int | None) -> Decimal | None:
    if paise is None:
        return None
    return (Decimal(paise) / 100).quantize(Decimal("0.01"))


def format_inr(paise: int | None) -> str:
    """Indian digit grouping: 1234567.8 -> "12,34,567.80"."""
    if paise is None:
        return ""
    sign = "-" if paise < 0 else ""
    rupees, p = divmod(abs(paise), 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"{sign}{digits}.{p:02d}"
