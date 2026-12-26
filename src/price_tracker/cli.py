import argparse
import asyncio
import logging
import os
import sys
from collections import Counter

from .config import ConfigError, load_site
from .notify import notify
from .report import write_report
from .runner import run_site
from .store import Store

EXIT = {"ok": 0, "suspicious": 3, "failed": 4}
WEBHOOK_ENV = "PRICE_TRACKER_WEBHOOK_URL"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="price-tracker", description="Track prices and stock.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="crawl one or more sites and record changes")
    run.add_argument("configs", nargs="+", metavar="site.yml")
    run.add_argument(
        "--accept", action="store_true", help="accept a large drop in product count as real"
    )
    report = commands.add_parser("report", help="write the Excel report")
    report.add_argument("-o", "--output", default="report.xlsx")
    report.add_argument("--site", help="only this site (the name in its config)")
    for command in (run, report):
        command.add_argument("--db", default="price_tracker.db")
    args = parser.parse_args(argv)
    logging.basicConfig(format="%(levelname)s: %(message)s")

    try:
        sites = [load_site(path) for path in getattr(args, "configs", [])]
    except ConfigError as error:
        print(f"config error: {error}", file=sys.stderr)
        return 2

    store = Store(args.db)
    try:
        if args.command == "report":
            print(f"report written: {write_report(store, args.output, args.site)}")
            return 0
        code = 0
        for site in sites:
            result = asyncio.run(run_site(site, store, accept_drop=args.accept))
            counts = Counter(change.kind for change in result.changes)
            summary = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items()))
            print(
                f"{site.name}: {result.status}, {result.products} products on "
                f"{result.pages} pages, {summary or 'no changes recorded'}"
            )
            if result.note:
                print(f"  {result.note}", file=sys.stderr)
            notify(os.environ.get(WEBHOOK_ENV), site.name, result.run_id, result.changes)
            code = max(code, EXIT[result.status])
        return code
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
