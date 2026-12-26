"""Turn one listing page into products, using the selectors from the site config."""

from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from .config import Field, Site
from .models import Product
from .money import parse_price


@dataclass
class Page:
    products: list[Product]
    broken: list[str | None]  # one entry per unreadable card: its key, if it had one
    next_url: str | None
    total: int | None


def extract(html: str, url: str, site: Site) -> Page:
    tree = LexborHTMLParser(html)
    products: list[Product] = []
    broken: list[str | None] = []
    for card in tree.css(site.item):
        values = {name: _value(card, spec) for name, spec in site.fields.items()}
        link = _absolute(url, values["url"])
        key = values.get("sku") or link
        try:
            if not (key and link and values["name"] and values["price"]):
                raise ValueError("missing field")
            price, currency = parse_price(values["price"], site.currency, site.decimal)
            stock = _stock(values["stock"], site) if "stock" in site.fields else None
            products.append(Product(key, values["name"], link, price, currency, stock))
        except ValueError:
            broken.append(key)

    next_url = total = None
    if site.next_page and (node := tree.css_first(site.next_page)):
        next_url = _absolute(url, node.attributes.get("href"))
    if site.total_items and (node := tree.css_first(site.total_items)):
        digits = "".join(c for c in node.text() if c.isdigit())
        total = int(digits) if digits else None
    return Page(products, broken, next_url, total)


def _value(card: LexborNode, spec: Field) -> str:
    node = card.css_first(spec.css)
    if node is None:
        return ""
    text = node.attributes.get(spec.attr) if spec.attr else node.text()
    text = " ".join((text or "").split())
    if spec.regex:
        match = spec.regex.search(text)
        text = match[match.lastindex or 0] if match else ""
    return text


def _absolute(base: str, href: str | None) -> str | None:
    if not href:
        return None
    url = urldefrag(urljoin(base, href)).url
    return url if urlsplit(url).scheme in ("http", "https") else None


def _stock(text: str, site: Site) -> str:
    if site.out_of_stock.search(text):
        return "Out of stock"
    if site.quantity and (match := site.quantity.search(text)):
        return f"In stock ({int(match[1])})" if int(match[1]) else "Out of stock"
    if site.in_stock.search(text):
        return "In stock"
    raise ValueError(f"unknown stock text {text!r}")
