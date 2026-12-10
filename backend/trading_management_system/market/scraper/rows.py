"""Turning one raw row (a dict of strings) into a validated price row."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y")

ALIASES = {
    "symbol": ("symbol", "scrip", "ticker", "stock symbol"),
    "trading_date": ("date", "trading_date", "business date", "trading date"),
    "open_price": ("open", "open_price", "open price"),
    "high_price": ("high", "high_price", "high price", "max price"),
    "low_price": ("low", "low_price", "low price", "min price"),
    "close_price": ("close", "close_price", "close price", "ltp"),
    "volume": ("volume", "shares traded", "total traded quantity", "qty"),
    "turnover": ("turnover", "total turnover", "amount"),
}


class RowError(ValueError):
    """The row cannot be used. The message says why."""


@dataclass
class PriceRow:
    symbol: str
    trading_date: date
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: int
    turnover: Decimal


def _normalise_keys(raw):
    return {str(k).strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items()}


def _pick(row, field, required=True):
    for name in ALIASES[field]:
        if name in row and row[name] not in (None, ""):
            return row[name]
    if required:
        raise RowError(f"missing {field}")
    return None


def _decimal(value, field):
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        raise RowError(f"{field} is not a number: {value!r}")
    if not number.is_finite():
        raise RowError(f"{field} is not a number: {value!r}")
    return number.quantize(Decimal("0.01"))


def _date(value):
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RowError(f"unreadable date: {value!r}")


def parse_row(raw, today=None):
    row = _normalise_keys(raw)
    today = today or date.today()

    symbol = str(_pick(row, "symbol")).strip().upper()
    trading_date = _date(_pick(row, "trading_date"))
    if trading_date > today:
        raise RowError(f"date is in the future: {trading_date}")

    open_p = _decimal(_pick(row, "open_price"), "open")
    high_p = _decimal(_pick(row, "high_price"), "high")
    low_p = _decimal(_pick(row, "low_price"), "low")
    close_p = _decimal(_pick(row, "close_price"), "close")
    if min(open_p, high_p, low_p, close_p) <= 0:
        raise RowError("prices must be greater than zero")
    if low_p > high_p:
        raise RowError("low is above high")
    if not (low_p <= open_p <= high_p and low_p <= close_p <= high_p):
        raise RowError("open/close are outside the low-high range")

    volume_value = _decimal(_pick(row, "volume"), "volume")
    if volume_value < 0 or volume_value != volume_value.to_integral_value():
        raise RowError("volume must be a whole number, zero or more")
    volume = int(volume_value)

    turnover_raw = _pick(row, "turnover", required=False)
    turnover = _decimal(turnover_raw, "turnover") if turnover_raw is not None else (close_p * volume).quantize(Decimal("0.01"))
    if turnover < 0:
        raise RowError("turnover cannot be negative")

    return PriceRow(symbol, trading_date, open_p, high_p, low_p, close_p, volume, turnover)
