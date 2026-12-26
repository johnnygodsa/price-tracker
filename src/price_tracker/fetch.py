"""A deliberately polite HTTP client: robots.txt, rate limit, backoff, conditional requests."""

import asyncio
import email.utils
import time
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

USER_AGENT = "price-tracker/0.1 (+https://github.com/johnnygodsa/price-tracker)"
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER = 120.0


class FetchError(Exception):
    pass


class Cache(Protocol):
    def cached(self, url: str) -> tuple[str | None, str | None, str] | None: ...
    def remember(self, url: str, etag: str | None, modified: str | None, body: str) -> None: ...


class Fetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        cache: Cache,
        requests_per_second: float,
        concurrency: int,
        retries: int = 4,
        backoff: float = 2.0,
    ) -> None:
        self.client = client
        self.cache = cache
        self.interval = 1 / requests_per_second
        self.retries = retries
        self.backoff = backoff
        self.requests = 0
        self.not_modified = 0
        self._slots = asyncio.Semaphore(concurrency)
        self._turn = asyncio.Lock()
        self._next_start = 0.0
        self._robots: dict[str, Protego] = {}
        self._robots_lock = asyncio.Lock()

    async def get(self, url: str) -> tuple[str, str]:
        """Return (final URL, body). Every redirect hop is checked against robots.txt."""
        hosts = {urlsplit(url).hostname}
        for _ in range(5):
            rules = await self._rules(url)
            if not rules.can_fetch(url, USER_AGENT):
                raise FetchError(f"robots.txt disallows {url}")
            cached = self.cache.cached(url)
            headers = {}
            if cached and cached[0]:
                headers["If-None-Match"] = cached[0]
            if cached and cached[1]:
                headers["If-Modified-Since"] = cached[1]
            response = await self._send(url, headers)
            if response.status_code == 304 and cached:
                self.not_modified += 1
                return url, cached[2]
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                if urlsplit(url).hostname not in hosts:
                    raise FetchError(f"redirected to another host: {url}")
                continue
            if response.status_code != 200:
                raise FetchError(f"HTTP {response.status_code} for {url}")
            etag = response.headers.get("etag")
            modified = response.headers.get("last-modified")
            if etag or modified:
                self.cache.remember(url, etag, modified, response.text)
            return url, response.text
        raise FetchError(f"too many redirects at {url}")

    async def _rules(self, url: str) -> Protego:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        async with self._robots_lock:
            if origin not in self._robots:
                response = await self._send(f"{origin}/robots.txt", {}, follow_redirects=True)
                status = response.status_code
                if status == 200:
                    text = response.text
                elif 400 <= status < 500 and status not in (401, 403, 429):
                    text = ""  # no robots.txt: nothing is disallowed
                else:
                    raise FetchError(f"cannot read robots.txt (HTTP {status}) at {origin}")
                rules = Protego.parse(text)
                self.interval = max(self.interval, rules.crawl_delay(USER_AGENT) or 0)
                self._robots[origin] = rules
        return self._robots[origin]

    async def _send(
        self, url: str, headers: dict[str, str], follow_redirects: bool = False
    ) -> httpx.Response:
        headers = {"User-Agent": USER_AGENT, **headers}
        async with self._slots:
            for attempt in range(self.retries + 1):
                await self._wait_turn()
                self.requests += 1
                delay = self.backoff * 2**attempt
                try:
                    response = await self.client.get(
                        url, headers=headers, follow_redirects=follow_redirects
                    )
                except httpx.TransportError as error:
                    failure = f"{type(error).__name__} for {url}"
                else:
                    if response.status_code not in RETRY_STATUS:
                        return response
                    failure = f"HTTP {response.status_code} for {url}"
                    asked = _retry_after(response.headers.get("retry-after"))
                    if asked > MAX_RETRY_AFTER:
                        raise FetchError(f"{failure}: server asks to wait {asked:.0f}s")
                    delay = max(delay, asked)
                if attempt < self.retries:
                    await asyncio.sleep(delay)
        raise FetchError(f"{failure} after {self.retries + 1} attempts")

    async def _wait_turn(self) -> None:
        async with self._turn:
            await asyncio.sleep(max(0.0, self._next_start - time.monotonic()))
            self._next_start = time.monotonic() + self.interval


def _retry_after(value: str | None) -> float:
    if not value:
        return 0.0
    if value.isdigit():
        return float(value)
    try:
        return max(0.0, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError):
        return 0.0
