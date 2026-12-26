"""A tiny fictional shop served on 127.0.0.1, so changes can be shown and tested offline.

Every product and price here is made up.
"""

import hashlib
import html
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PER_PAGE = 4
BASE_PRICES = {
    "Aurora Desk Lamp": 3990,
    "Birchwood Monitor Stand": 5400,
    "Cobalt Water Bottle": 1850,
    "Drift Wireless Mouse": 2999,
    "Ember Ceramic Mug": 1275,
    "Fjord Laptop Sleeve": 3450,
    "Granite Bookends": 2200,
    "Harbor Canvas Tote": 1600,
    "Iris Notebook Set": 990,
    "Juniper Scented Candle": 1425,
    "Kestrel Mechanical Keyboard": 11900,
    "Linen Cable Organiser": 850,
}
# day -> {product: new price in cents}
PRICE_MOVES = {
    2: {"Kestrel Mechanical Keyboard": 10900, "Ember Ceramic Mug": 1395},
    3: {"Aurora Desk Lamp": 3490, "Fjord Laptop Sleeve": 3650},
    4: {"Kestrel Mechanical Keyboard": 9900, "Birchwood Monitor Stand": 5900},
    5: {"Aurora Desk Lamp": 4290, "Drift Wireless Mouse": 2499},
    6: {"Kestrel Mechanical Keyboard": 10400, "Fjord Laptop Sleeve": 3200},
}


def catalogue(day: int = 1) -> list[dict]:
    """The shop on a given day, 1 to 6. Prices are integer cents."""
    prices = dict(BASE_PRICES)
    for past in range(2, day + 1):
        prices.update(PRICE_MOVES.get(past, {}))
    if day >= 3:
        del prices["Granite Bookends"]
    if day >= 4:
        prices["Meadow Plant Pot"] = 1990
    sold_out = {"Cobalt Water Bottle"} if 2 <= day <= 4 else set()
    if day >= 5:
        sold_out.add("Juniper Scented Candle")
    return [
        {"name": name, "price": f"${cents / 100:,.2f}", "stock": name not in sold_out}
        for name, cents in prices.items()
    ]


class DemoStore:
    """Attributes can be changed between requests to simulate the real world."""

    def __init__(self, products: list[dict] | None = None) -> None:
        self.products = catalogue() if products is None else products
        self.redesigned = False  # renames the price element
        self.loop = False  # the last page links back to the first
        self.failures: list[int] = []  # status codes returned before the next successes
        self.robots = ""
        self.log: list[tuple[float, str, int]] = []
        self.user_agents: set[str] = set()
        store = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, body, headers = store.respond(self.path, self.headers)
                store.log.append((time.monotonic(), self.path, status))
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def respond(self, path: str, headers) -> tuple[int, bytes, dict[str, str]]:
        self.user_agents.add(headers.get("User-Agent", ""))
        if path == "/robots.txt":
            return (200, self.robots.encode(), {}) if self.robots else (404, b"", {})
        if self.failures:
            return self.failures.pop(0), b"", {"Retry-After": "0"}
        number = int(path.partition("?page=")[2] or 1)
        body = self.page(number).encode()
        etag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
        if headers.get("If-None-Match") == etag:
            return 304, b"", {"ETag": etag}
        return 200, body, {"ETag": etag, "Content-Type": "text/html; charset=utf-8"}

    def page(self, number: int) -> str:
        start = (number - 1) * PER_PAGE
        price_class = "amount" if self.redesigned else "price"
        cards = "".join(
            f'<div class="product"><a href="/item/{slug(p["name"])}">{html.escape(p["name"])}</a>'
            f'<span class="{price_class}">{html.escape(p["price"])}</span>'
            f'<span class="stock">{"In stock" if p["stock"] else "Sold out"}</span></div>'
            for p in self.products[start : start + PER_PAGE]
        )
        after = ""
        if start + PER_PAGE < len(self.products):
            after = f'<a class="next" href="/?page={number + 1}">next</a>'
        elif self.loop:
            after = '<a class="next" href="/">next</a>'
        return (
            f"<html><body><p id='total'>{len(self.products)} items</p>{cards}{after}</body></html>"
        )

    def config(self, **overrides: object) -> dict:
        """The same structure as a YAML file in sites/."""
        return {
            "name": "demo-store",
            "start_urls": [f"{self.url}/"],
            "item": "div.product",
            "fields": {
                "name": "a",
                "url": {"css": "a", "attr": "href"},
                "price": "span.price",
                "stock": "span.stock",
            },
            "next_page": "a.next",
            "total_items": "#total",
            "currency": "USD",
            "requests_per_second": 10,
        } | overrides


def slug(name: str) -> str:
    return name.lower().replace(" ", "-")
