from decimal import Decimal

import pytest

from price_tracker.config import ConfigError, load_site, parse_site
from price_tracker.money import parse_price


@pytest.mark.parametrize(
    "text, amount, currency",
    [
        ("£51.77", "51.77", "GBP"),
        ("$1,178.99", "1178.99", "USD"),
        ("1.234,56 €", "1234.56", "EUR"),
        ("EUR 1 234,50", "1234.50", "EUR"),
        ("CHF 1'299.00", "1299.00", "CHF"),
        ("NT$ 1,299", "1299", "TWD"),
        ("¥12,800", "12800", "JPY"),
        ("12,5 PLN", "12.5", "PLN"),
        ("$1,234,567", "1234567", "USD"),
        ("$0.125", "0.125", "USD"),
    ],
)
def test_prices(text, amount, currency):
    assert parse_price(text) == (Decimal(amount), currency)


def test_pinned_decimal_mark_and_config_currency():
    assert parse_price("1.234", decimal=".")[0] == Decimal("1.234")
    assert parse_price("1.234", decimal=",")[0] == Decimal("1234")
    assert parse_price("$5", currency="AUD")[1] == "AUD"
    assert parse_price("€5", currency="USD")[1] == "EUR"


@pytest.mark.parametrize("text", ["", "Sold out", "$10 - $20", "Was 12 now 10", "-$5.00"])
def test_unreadable_prices(text):
    with pytest.raises(ValueError):
        parse_price(text)


def test_bundled_configs_load():
    from pathlib import Path

    configs = list((Path(__file__).parent.parent / "sites").glob("*.yml"))
    assert len(configs) == 2
    for path in configs:
        load_site(path)


@pytest.mark.parametrize(
    "change",
    [
        {"start_urls": ["file:///etc/hosts"]},
        {"requests_per_second": 100},
        {"typo_key": 1},
        {"name": "../escape"},
        {"fields": {"name": "a"}},
    ],
)
def test_bad_config_is_rejected(change):
    valid = {
        "name": "x",
        "start_urls": ["https://example.com/"],
        "item": "li",
        "fields": {"name": "a", "url": "a", "price": "b"},
    }
    with pytest.raises(ConfigError):
        parse_site(valid | change)
