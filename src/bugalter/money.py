from decimal import Decimal, ROUND_HALF_UP

TIYIN = Decimal("100")


def parse_money(value: str | None) -> int:
    raw = (value or "0").strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not raw:
        return 0
    amount = Decimal(raw)
    return int((amount * TIYIN).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_money(tiyin: int, locale: str = "ru") -> str:
    sign = "-" if tiyin < 0 else ""
    n = abs(int(tiyin))
    whole, frac = divmod(n, 100)
    grouped = f"{whole:,}".replace(",", " ")
    formatted = f"{sign}{grouped}.{frac:02d}"
    suffix = {"uz": "so'm", "uz-Cyrl": "сўм"}.get(locale, "сум")
    return f"{formatted} {suffix}"


def format_qty(milli: int) -> str:
    sign = "-" if milli < 0 else ""
    n = abs(int(milli))
    whole, frac = divmod(n, 1000)
    if frac == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{frac:03d}".rstrip("0")


def split_vat(gross_tiyin: int, vat_bp: int) -> tuple[int, int]:
    """vat_bp: 1200 = 12.00%."""
    if vat_bp <= 0:
        return gross_tiyin, 0
    rate = Decimal(vat_bp) / Decimal("10000")
    gross = Decimal(gross_tiyin)
    net = (gross / (Decimal("1") + rate)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    vat = int(gross - net)
    return int(net), vat
