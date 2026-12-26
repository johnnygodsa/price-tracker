"""One run: crawl every listing, judge the result, then record what changed."""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from .config import Site
from .diff import compare, problems
from .extract import extract
from .fetch import Fetcher, FetchError
from .models import Change, Product
from .store import Store


@dataclass
class Crawl:
    products: dict[str, Product] = field(default_factory=dict)
    broken: list[str | None] = field(default_factory=list)
    totals: list[int | None] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    truncated: bool = False
    pages: int = 0


@dataclass
class Result:
    run_id: int
    status: str  # ok | suspicious | failed
    products: int
    pages: int
    note: str
    changes: list[Change]


async def crawl(site: Site, fetcher: Fetcher) -> Crawl:
    result = Crawl()
    hosts = {urlsplit(url).hostname for url in site.start_urls}
    visited: set[str] = set()

    async def listing(url: str | None) -> None:
        total_index = len(result.totals)
        result.totals.append(None)
        while url:
            if url in visited:
                result.warnings.append(f"pagination loop stopped at {url}")
                return
            if urlsplit(url).hostname not in hosts:
                raise FetchError(f"next page points to another host: {url}")
            if result.pages >= site.max_pages:
                result.truncated = True
                return
            visited.add(url)
            result.pages += 1
            final_url, html = await fetcher.get(url)
            page = extract(html, final_url, site)
            if result.totals[total_index] is None:
                result.totals[total_index] = page.total
            for product in page.products:
                result.products.setdefault(product.key, product)
            result.broken.extend(page.broken)
            url = page.next_url

    tasks = [asyncio.create_task(listing(url)) for url in site.start_urls]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return result


async def run_site(
    site: Site,
    store: Store,
    *,
    accept_drop: bool = False,
    now: datetime | None = None,
    backoff: float = 2.0,
) -> Result:
    started = (now or datetime.now(timezone.utc)).replace(tzinfo=None)
    clock = time.monotonic()
    async with httpx.AsyncClient(timeout=30) as client:
        fetcher = Fetcher(
            client, store, site.requests_per_second, site.concurrency, backoff=backoff
        )
        try:
            found, error = await crawl(site, fetcher), None
        except FetchError as failure:
            found, error = Crawl(), str(failure)

    with store.transaction():
        known = store.known(site.name)
        previous = store.last_count(site.name)
        unreadable = {key for key in found.broken if key}
        # A product quoted in another currency cannot be compared: keep the stored one.
        for key, product in list(found.products.items()):
            if key in known and known[key].currency != product.currency:
                del found.products[key]
                found.broken.append(key)
                unreadable.add(key)

        if error:
            status, issues = "failed", [error]
        else:
            listed = None if None in found.totals else sum(found.totals)
            issues = problems(
                site, len(found.products), len(found.broken), previous, listed, accept_drop
            )
            if found.truncated:
                issues.append(f"stopped at max_pages={site.max_pages}")
            status = "suspicious" if issues else "ok"

        note = "; ".join(issues + found.warnings)
        run_id = store.add_run(
            site=site.name,
            started_at=started.isoformat(timespec="seconds"),
            seconds=round(time.monotonic() - clock, 1),
            status=status,
            pages=found.pages,
            requests=fetcher.requests,
            not_modified=fetcher.not_modified,
            products=len(found.products),
            note=note,
        )
        changes: list[Change] = []
        if status == "ok":
            changes, updates = compare(known, found.products, unreadable, previous is None)
            store.apply(run_id, site.name, known, updates, changes)
    return Result(run_id, status, len(found.products), found.pages, note, changes)
