"""SQLite storage. Prices are kept as text so Decimal values survive unchanged."""

import sqlite3
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields
from decimal import Decimal
from pathlib import Path

from .models import Change, Known

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, site TEXT NOT NULL, started_at TEXT NOT NULL,
    seconds REAL NOT NULL, status TEXT NOT NULL, pages INTEGER NOT NULL,
    requests INTEGER NOT NULL, not_modified INTEGER NOT NULL,
    products INTEGER NOT NULL, changes INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS products (
    site TEXT, key TEXT, name TEXT NOT NULL, url TEXT NOT NULL, price TEXT NOT NULL,
    currency TEXT NOT NULL, stock TEXT, misses INTEGER NOT NULL, active INTEGER NOT NULL,
    first_run INTEGER NOT NULL, last_run INTEGER NOT NULL, PRIMARY KEY (site, key));
CREATE TABLE IF NOT EXISTS prices (
    run_id INTEGER, site TEXT, key TEXT, price TEXT NOT NULL, currency TEXT NOT NULL,
    PRIMARY KEY (site, key, run_id));
CREATE TABLE IF NOT EXISTS changes (
    run_id INTEGER, site TEXT, kind TEXT, key TEXT, name TEXT, url TEXT, currency TEXT,
    old_price TEXT, new_price TEXT, old_stock TEXT, new_stock TEXT);
CREATE TABLE IF NOT EXISTS http_cache (
    url TEXT PRIMARY KEY, etag TEXT, modified TEXT, body BLOB NOT NULL);
"""


def money(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


class Store:
    def __init__(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def rows(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def cached(self, url: str) -> tuple[str | None, str | None, str] | None:
        row = self.db.execute("SELECT * FROM http_cache WHERE url = ?", (url,)).fetchone()
        if row is None:
            return None
        return row["etag"], row["modified"], zlib.decompress(row["body"]).decode()

    def remember(self, url: str, etag: str | None, modified: str | None, body: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO http_cache VALUES (?, ?, ?, ?)",
            (url, etag, modified, zlib.compress(body.encode())),
        )

    def last_count(self, site: str) -> int | None:
        """Product count of the last accepted run, or None if there is none yet."""
        row = self.db.execute(
            "SELECT products FROM runs WHERE site = ? AND status = 'ok' ORDER BY id DESC", (site,)
        ).fetchone()
        return row["products"] if row else None

    def known(self, site: str) -> dict[str, Known]:
        names = [f.name for f in fields(Known)]
        result = {}
        for row in self.rows("SELECT * FROM products WHERE site = ?", (site,)):
            values = {name: row[name] for name in names}
            values["price"] = Decimal(row["price"])
            values["active"] = bool(row["active"])
            result[row["key"]] = Known(**values)
        return result

    def add_run(self, **values: object) -> int:
        columns = ", ".join(values)  # column names come from code, values are parameters
        marks = ", ".join("?" * len(values))
        sql = f"INSERT INTO runs ({columns}) VALUES ({marks})"
        return self.db.execute(sql, tuple(values.values())).lastrowid

    def apply(
        self,
        run_id: int,
        site: str,
        known: dict[str, Known],
        updates: list[Known],
        changes: list[Change],
    ) -> None:
        for p in updates:
            old = known.get(p.key)
            seen = p.misses == 0
            if seen and (old is None or old.price != p.price or old.currency != p.currency):
                self.db.execute(
                    "INSERT INTO prices VALUES (?, ?, ?, ?, ?)",
                    (run_id, site, p.key, str(p.price), p.currency),
                )
            self.db.execute(
                """INSERT INTO products VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (site, key) DO UPDATE SET name = excluded.name, url = excluded.url,
                price = excluded.price, currency = excluded.currency, stock = excluded.stock,
                misses = excluded.misses, active = excluded.active,
                last_run = CASE WHEN excluded.misses = 0 THEN excluded.last_run
                    ELSE last_run END""",
                (site, p.key, p.name, p.url, str(p.price), p.currency, p.stock, p.misses,
                 p.active, run_id, run_id),
            )  # fmt: skip
        self.db.executemany(
            "INSERT INTO changes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (run_id, site, c.kind, c.key, c.name, c.url, c.currency,
                 None if c.old_price is None else str(c.old_price),
                 None if c.new_price is None else str(c.new_price),
                 c.old_stock, c.new_stock)
                for c in changes
            ],
        )  # fmt: skip
        self.db.execute("UPDATE runs SET changes = ? WHERE id = ?", (len(changes), run_id))
