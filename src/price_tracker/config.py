"""One YAML file per site: where the listing is and how to read a product card."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml

FIELDS = ("name", "url", "price", "stock", "sku")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    css: str
    attr: str | None = None
    regex: re.Pattern[str] | None = None


@dataclass(frozen=True)
class Site:
    name: str
    start_urls: list[str]
    item: str
    fields: dict[str, Field]
    next_page: str | None = None
    total_items: str | None = None
    currency: str = ""
    decimal: str = "auto"
    in_stock: re.Pattern[str] = field(default=re.compile(r"(?i)\bin stock\b"))
    out_of_stock: re.Pattern[str] = field(default=re.compile(r"(?i)out of stock|sold out"))
    quantity: re.Pattern[str] | None = None
    requests_per_second: float = 1.0
    concurrency: int = 2
    max_pages: int = 500
    max_drop_percent: float = 20.0
    max_missing_percent: float = 5.0


def load_site(path: str | Path) -> Site:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return parse_site(raw)
    except (OSError, yaml.YAMLError, ValueError, TypeError, re.error) as error:
        raise ConfigError(f"{Path(path).name}: {error}") from error


def parse_site(raw: dict) -> Site:
    if not isinstance(raw, dict):
        raise ConfigError("expected a mapping")
    data = dict(raw)
    if unknown := set(data) - set(Site.__dataclass_fields__):
        raise ConfigError(f"unknown keys: {', '.join(sorted(unknown))}")
    if missing := {"name", "start_urls", "item", "fields"} - set(data):
        raise ConfigError(f"missing keys: {', '.join(sorted(missing))}")
    if not re.fullmatch(r"[\w.-]+", str(data["name"])):
        raise ConfigError("name may only use letters, digits, '.', '-' and '_'")
    urls = data["start_urls"]
    if not isinstance(urls, list) or not urls:
        raise ConfigError("start_urls must be a non-empty list")
    for url in urls:
        parts = urlsplit(str(url))
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConfigError(f"not an http(s) URL: {url}")

    data["fields"] = {name: _field(name, spec) for name, spec in data["fields"].items()}
    if missing := {"name", "url", "price"} - set(data["fields"]):
        raise ConfigError(f"fields must include: {', '.join(sorted(missing))}")
    for key in ("in_stock", "out_of_stock", "quantity"):
        if data.get(key):
            data[key] = re.compile(data[key])
    site = Site(**data)

    if site.decimal not in ("auto", ".", ","):
        raise ConfigError('decimal must be "auto", "." or ","')
    if not 0 < site.requests_per_second <= 10 or not 1 <= site.concurrency <= 8:
        raise ConfigError("requests_per_second must be in (0, 10] and concurrency in [1, 8]")
    if site.max_pages < 1:
        raise ConfigError("max_pages must be at least 1")
    if not (0 <= site.max_drop_percent <= 100 and 0 <= site.max_missing_percent <= 100):
        raise ConfigError("percentages must be between 0 and 100")
    return site


def _field(name: str, spec: object) -> Field:
    if name not in FIELDS:
        raise ConfigError(f"unknown field: {name}")
    if isinstance(spec, str):
        return Field(spec)
    if not isinstance(spec, dict) or "css" not in spec or set(spec) - {"css", "attr", "regex"}:
        raise ConfigError(f"field {name} needs 'css' and optionally 'attr', 'regex'")
    regex = re.compile(spec["regex"]) if "regex" in spec else None
    return Field(spec["css"], spec.get("attr"), regex)
