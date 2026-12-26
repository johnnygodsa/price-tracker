import asyncio

import pytest
from demo_store import DemoStore

from price_tracker.config import parse_site
from price_tracker.runner import run_site
from price_tracker.store import Store


def product(name: str, price: str = "$10.00", stock: bool = True) -> dict:
    return {"name": name, "price": price, "stock": stock}


@pytest.fixture
def shop():
    server = DemoStore([product(f"Item {n}") for n in range(1, 11)])
    yield server
    server.close()


@pytest.fixture
def store(tmp_path):
    database = Store(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def run(shop, store):
    def once(config: dict | None = None, **kwargs):
        site = parse_site(shop.config(**(config or {})))
        return asyncio.run(run_site(site, store, backoff=0.01, **kwargs))

    return once
