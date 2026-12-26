"""Price text to Decimal, including thousands separators and European decimals."""

import re
from decimal import Decimal

SYMBOLS = {"NT$": "TWD", "US$": "USD", "A$": "AUD", "C$": "CAD", "HK$": "HKD"}
SYMBOLS |= {"£": "GBP", "€": "EUR", "¥": "JPY", "₹": "INR", "$": "USD"}
CODES = "AUD|CAD|CHF|CNY|DKK|EUR|GBP|HKD|INR|JPY|NOK|NZD|PLN|SEK|SGD|TWD|USD"
NUMBER = re.compile(r"\d+(?:[.,'\s\u00a0\u202f]\d{3}(?!\d))*(?:[.,]\d+)?")


def parse_price(text: str, currency: str = "", decimal: str = "auto") -> tuple[Decimal, str]:
    """Return (amount, ISO currency). Raises ValueError rather than guess between numbers.

    `decimal` pins the decimal mark ("." or ","). In auto mode a single separator followed
    by exactly three digits ("1.234") is read as a thousands separator.
    """
    numbers = NUMBER.findall(text)
    if len(numbers) != 1:
        raise ValueError(f"expected one number in {text!r}")
    if re.search(rf"-\s*[^\w\s]*\s*{re.escape(numbers[0])}", text):
        raise ValueError(f"negative price {text!r}")
    digits = re.sub(r"['\s\u00a0\u202f]", "", numbers[0])
    mark = decimal if decimal != "auto" else _decimal_mark(digits)
    thousands = {".": ",", ",": "."}.get(mark, "[.,]")
    digits = re.sub("[.,]" if not mark else re.escape(thousands), "", digits)
    if digits.count(",") + digits.count(".") > 1:
        raise ValueError(f"ambiguous number {text!r}")
    return Decimal(digits.replace(",", ".")), _currency(text, currency)


def _decimal_mark(digits: str) -> str:
    marks = re.findall(r"[.,]", digits)
    if not marks:
        return ""
    if len(set(marks)) == 2:
        return marks[-1]
    head, _, tail = digits.rpartition(marks[0])
    if len(marks) > 1 or (len(tail) == 3 and head != "0"):
        return ""
    return marks[0]


def _currency(text: str, default: str) -> str:
    if code := re.search(rf"(?<![A-Z])({CODES})(?![A-Z])", text):
        return code[1]
    for symbol, code in SYMBOLS.items():
        if symbol in text:
            # A bare "$" or "¥" is shared by several currencies: trust the site config.
            return default if symbol in ("$", "¥") and default else code
    return default
