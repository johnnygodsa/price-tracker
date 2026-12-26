# price-tracker

Crawls online catalogues on a schedule, records price and stock changes, and writes them to an
Excel report.

This is a demonstration project, not client work.

![Changes and price history from the demo report](docs/cover.png)

## Features

- One YAML file per site (listing URLs, pagination, CSS selectors, parsing rules). Adding a site
  needs no code.
- Change types: new, removed (only after two consecutive misses), price up, price down, stock.
- Guards against false alarms: a run is marked suspicious and records **no changes** if too many
  products lack required fields, the product count drops sharply, or the count the site itself
  shows is not reached. Any page that cannot be fetched fails the whole run.
- Polite by design: obeys `robots.txt` (including wildcards and `Crawl-delay`), identifies itself,
  limits rate and concurrency, backs off on 429/5xx, and sends conditional requests.
  It does not bypass bot protection.
- Prices are `Decimal`: thousands separators, European decimals and currency codes or symbols.
- Excel report: Changes, Current prices, Price history (with a line chart) and Run log, with real
  numbers and dates, filters, frozen headers, and scraped text never treated as a formula.
- Optional webhook, sent only when something changed.

## Quick start

Python 3.10 or newer.

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Offline demo (a fictional shop on `127.0.0.1`):

```bash
python examples/demo.py         # writes demo_output/report.xlsx
```

Real practice sites:

```bash
price-tracker run sites/books.yml sites/webscraper-electronics.yml
price-tracker report -o report.xlsx
```

### About the demo data

The prices on the practice sites do not change, so repeated runs against them report no changes.
The changes shown in the screenshots come from `examples/demo.py`: a local fake shop with made-up
products and made-up dates, served in successive versions. Its seventh day simulates a site
redesign, which is rejected as suspicious.

One real run of each bundled config, in December 2026:

| Config | Products collected | Count shown by the site | Pages | Time |
| --- | --- | --- | --- | --- |
| `books.yml` | 1000 | 1000 | 50 | 51 s |
| `webscraper-electronics.yml` | 147 | 147 (117 + 21 + 9) | 26 | 27 s |

## How it works

```
YAML config -> fetch (robots, rate limit, retry) -> extract -> quality checks -> compare -> SQLite
                                                                                  |-> Excel report
                                                                                  `-> webhook
```

The first accepted run is the baseline and reports nothing. Later runs are compared with the stored
state inside one SQLite transaction. Price history stores a point only when a price changes.

![Changes sheet](docs/changes.png)

![Price history chart](docs/chart.png)

### Adding a site

```yaml
name: example-shop
start_urls: [https://shop.example.com/catalogue]
item: div.product-card          # one element per product
fields:
  name: {css: a.title, attr: title}
  url: {css: a.title, attr: href}
  price: .price
  stock: .availability          # optional
  sku: {css: .sku, regex: 'SKU: (\S+)'}   # optional, used as the product key instead of the URL
next_page: a[rel=next]
total_items: .result-count      # optional, the count the site shows
currency: EUR
decimal: ","                    # "auto" (default), "." or ","
requests_per_second: 1
concurrency: 2
max_drop_percent: 20
max_missing_percent: 5
```

Other keys: `in_stock`, `out_of_stock` and `quantity` (regular expressions for the stock text) and
`max_pages`.

### Command line

```
price-tracker run site.yml [more.yml ...] [--db price_tracker.db] [--accept]
price-tracker report [-o report.xlsx] [--site NAME] [--db price_tracker.db]
```

Exit codes: `0` ok, `2` config error, `3` suspicious run, `4` fetch failed.
If the product count really did drop, run once with `--accept`.

Webhook: set `PRICE_TRACKER_WEBHOOK_URL` in the environment. The JSON body has `text`, `site`,
`run_id`, `counts` and up to 50 `changes`. A failed delivery is logged and does not affect the data
or the exit code; it is not retried.

## Scheduling

Nothing is scheduled for you. These are examples; adjust the paths.

cron, daily at 06:00:

```cron
0 6 * * * cd /opt/price-tracker && .venv/bin/price-tracker run sites/books.yml && .venv/bin/price-tracker report
```

Windows Task Scheduler:

```bat
schtasks /Create /SC DAILY /ST 06:00 /TN price-tracker ^
  /TR "cmd /c cd /d C:\apps\price-tracker && .venv\Scripts\price-tracker run sites\books.yml"
```

GitHub Actions (save as `.github/workflows/track.yml`). The database is carried between runs in the
Actions cache, which GitHub can evict; use durable storage for history you need to keep.

```yaml
name: Track prices
on:
  schedule: [{cron: "0 6 * * *"}]
  workflow_dispatch:
permissions:
  contents: read
concurrency: track-prices
jobs:
  track:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.13"}
      - uses: actions/cache/restore@v4
        with: {path: price_tracker.db, key: "db-${{ github.run_id }}", restore-keys: db-}
      - run: pip install .
      - run: price-tracker run sites/books.yml
        env:
          PRICE_TRACKER_WEBHOOK_URL: ${{ secrets.PRICE_TRACKER_WEBHOOK_URL }}
      - run: price-tracker report
      - uses: actions/cache/save@v4
        if: always()
        with: {path: price_tracker.db, key: "db-${{ github.run_id }}"}
      - uses: actions/upload-artifact@v4
        with: {name: report, path: report.xlsx}
```

## Limitations

- Reads server-rendered HTML only. Pages that build the catalogue with JavaScript need a different
  fetcher.
- Pagination follows a "next" link. Page-number templates, infinite scroll and JSON APIs are not
  supported.
- Only listing pages are read, not product detail pages. Product variants are not tracked.
- A product is identified by its URL (or `sku`); if a site changes its URLs, they appear as new and,
  two runs later, the old ones as removed.
- The webhook has been tested only against a fake; no particular chat service was tried.
- The scheduling examples have not been run.
- Check a site's terms of use before tracking it.

## Tests

```bash
ruff check && ruff format --check && pytest
```

The tests run offline against the local fake shop: every change type, the redesign and count-drop
guards, pagination loops, `robots.txt`, rate limiting, retries, conditional requests, price parsing,
config validation and the report.

## License

MIT, johnnygodsa.

Built with AI coding tools (Claude Code), reviewed and tested before release.
