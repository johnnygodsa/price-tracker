"""Six days of the fictional shop, ending with a broken redesign. Writes demo_output/."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

from demo_store import DemoStore, catalogue

from price_tracker.config import parse_site
from price_tracker.report import write_report
from price_tracker.runner import run_site
from price_tracker.store import Store

OUT = Path("demo_output")


def main() -> None:
    database = OUT / "demo.db"
    if database.exists():
        database.unlink()
    shop = DemoStore()
    store = Store(database)
    try:
        site = parse_site(shop.config())
        first = datetime(2026, 1, 5, 6, 0)
        for day in range(1, 8):
            shop.products = catalogue(min(day, 6))
            shop.redesigned = day == 7
            result = asyncio.run(run_site(site, store, now=first + timedelta(days=day - 1)))
            print(f"day {day}: {result.status}, {result.products} products {result.note}")
            for change in result.changes:
                before = change.old_price if change.kind != "stock" else change.old_stock
                after = change.new_price if change.kind != "stock" else change.new_stock
                print(f"    {change.kind:<10} {change.name}: {before or '-'} -> {after or '-'}")
        print(f"report: {write_report(store, OUT / 'report.xlsx')}")
    finally:
        store.close()
        shop.close()


if __name__ == "__main__":
    main()
