"""Excel report: Changes, Current prices, Price history (with a chart) and Run log."""

from copy import copy
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .store import Store, money

CHART_PRODUCTS = 5
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
KIND_FILLS = {
    "Price down": "DDF2DD",
    "Price up": "FBE0DC",
    "New": "DCEBFA",
    "Removed": "E7E7E7",
    "Stock": "FFF1CC",
}
MONEY = "#,##0.00"
DATE = "yyyy-mm-dd hh:mm"


def write_report(store: Store, path: str | Path, site: str | None = None) -> Path:
    args = (site, site)
    only = "(? IS NULL OR {0}.site = ?)"
    book = Workbook()

    changes = store.rows(
        f"SELECT c.*, r.started_at FROM changes c JOIN runs r ON r.id = c.run_id "
        f"WHERE {only.format('c')} ORDER BY c.run_id DESC, c.kind, c.name",
        args,
    )
    rows = []
    for c in changes:
        old, new = money(c["old_price"]), money(c["new_price"])
        moved = old is not None and new is not None
        rows.append([
            _date(c["started_at"]), c["site"], c["kind"].replace("_", " ").capitalize(),
            c["name"], old, new, new - old if moved else None,
            float((new - old) / old) if moved and old else None,
            c["currency"], c["old_stock"], c["new_stock"], c["url"],
        ])  # fmt: skip
    sheet = book.active
    sheet.title = "Changes"
    _table(
        sheet,
        ["Date (UTC)", "Site", "Change", "Product", "Old price", "New price", "Difference",
         "Change %", "Currency", "Old stock", "New stock", "URL"],
        rows,
        [18, 14, 13, 40, 12, 12, 12, 11, 10, 15, 15, 60],
        {1: DATE, 5: MONEY, 6: MONEY, 7: "+#,##0.00;-#,##0.00", 8: "+0.0%;-0.0%"},
    )  # fmt: skip
    for row in sheet.iter_rows(min_row=2, min_col=3, max_col=3):
        if colour := KIND_FILLS.get(row[0].value):
            row[0].fill = PatternFill("solid", fgColor=colour)

    current = store.rows(
        f"SELECT p.*, f.started_at AS first_at, l.started_at AS last_at FROM products p "
        f"JOIN runs f ON f.id = p.first_run JOIN runs l ON l.id = p.last_run "
        f"WHERE p.active AND {only.format('p')} ORDER BY p.site, p.name",
        args,
    )
    _table(
        book.create_sheet("Current prices"),
        ["Site", "Product", "Price", "Currency", "Stock", "First seen (UTC)",
         "Last seen (UTC)", "Missed runs", "URL"],
        [[p["site"], p["name"], money(p["price"]), p["currency"], p["stock"],
          _date(p["first_at"]), _date(p["last_at"]), p["misses"], p["url"]] for p in current],
        [14, 48, 12, 10, 16, 18, 18, 13, 70],
        {3: MONEY, 6: DATE, 7: DATE},
    )  # fmt: skip

    _history(book.create_sheet("Price history"), store, args, only)

    runs = store.rows(f"SELECT * FROM runs r WHERE {only.format('r')} ORDER BY id DESC", args)
    _table(
        book.create_sheet("Run log"),
        ["Run", "Site", "Started (UTC)", "Seconds", "Status", "Pages", "Requests",
         "Not modified", "Products", "Changes", "Notes"],
        [[r["id"], r["site"], _date(r["started_at"]), r["seconds"], r["status"], r["pages"],
          r["requests"], r["not_modified"], r["products"], r["changes"], r["note"]]
         for r in runs],
        [7, 14, 18, 10, 12, 8, 11, 14, 11, 10, 80],
        {3: DATE},
    )  # fmt: skip

    _use_calibri(book)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def _history(sheet: Worksheet, store: Store, args: tuple, only: str) -> None:
    """A list of every recorded price, plus a chart of the products that moved most."""
    points = store.rows(
        f"SELECT h.*, p.name, p.last_run, r.started_at FROM prices h "
        f"JOIN products p USING (site, key) JOIN runs r ON r.id = h.run_id "
        f"WHERE {only.format('h')} ORDER BY h.site, p.name, h.run_id",
        args,
    )
    _table(
        sheet,
        ["Date (UTC)", "Site", "Product", "Price", "Currency"],
        [[_date(h["started_at"]), h["site"], h["name"], money(h["price"]), h["currency"]]
         for h in points],
        [18, 14, 40, 12, 10],
        {1: DATE, 4: MONEY},
    )  # fmt: skip

    series: dict[tuple[str, str], list] = {}
    for point in points:
        series.setdefault((point["site"], point["key"]), []).append(point)
    moved = sorted((s for s in series.values() if len(s) > 1), key=len, reverse=True)
    if not moved:
        sheet["G2"] = "The chart appears after a price has changed between two runs."
        return
    # One axis can only hold one currency.
    currency = moved[0][-1]["currency"]
    top = [s for s in moved if s[-1]["currency"] == currency][:CHART_PRODUCTS]
    sites = sorted({s[0]["site"] for s in top})
    marks = ", ".join("?" * len(sites))
    runs = store.rows(
        f"SELECT id, started_at FROM runs WHERE status = 'ok' AND site IN ({marks}) ORDER BY id",
        tuple(sites),
    )

    first = 7  # column G
    _cell(sheet, 1, first, "Run (UTC)")
    for column, data in enumerate(top, first + 1):
        _cell(sheet, 1, column, data[0]["name"])
    for row, run in enumerate(runs, 2):
        _cell(sheet, row, first, _date(run["started_at"]).strftime("%d %b %H:%M"))
        for column, data in enumerate(top, first + 1):
            price: Decimal | None = None
            if run["id"] <= data[0]["last_run"]:
                for point in data:
                    if point["run_id"] <= run["id"]:
                        price = money(point["price"])
            _cell(sheet, row, column, price).number_format = MONEY
    for column in range(first, first + len(top) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 18
        _style_header(sheet.cell(1, column))

    chart = LineChart()
    # The currency is in the title: Excel draws an axis title over the tick labels.
    chart.title = ", ".join(filter(None, ["Price history", currency]))
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.width, chart.height = 26, 12
    chart.legend.position = "b"
    chart.legend.overlay = chart.title.overlay = False
    last_row = len(runs) + 1
    chart.add_data(
        Reference(sheet, min_col=first + 1, max_col=first + len(top), min_row=1, max_row=last_row),
        titles_from_data=True,
    )
    chart.set_categories(Reference(sheet, min_col=first, min_row=2, max_row=last_row))
    for line in chart.series:
        line.smooth = False
    sheet.add_chart(chart, f"G{last_row + 2}")


def _use_calibri(book: Workbook) -> None:
    """The default theme font turns into a serif face on some Excel locales."""
    for sheet in book:
        for row in sheet.iter_rows():
            for cell in row:
                font = copy(cell.font)
                font.name, font.scheme = "Calibri", None
                cell.font = font


def _table(
    sheet: Worksheet,
    headers: list[str],
    rows: list[list],
    widths: list[int],
    formats: dict[int, str],
) -> None:
    for column, (title, width) in enumerate(zip(headers, widths, strict=True), 1):
        _style_header(_cell(sheet, 1, column, title))
        sheet.column_dimensions[get_column_letter(column)].width = width
    for r, values in enumerate(rows, 2):
        for column, value in enumerate(values, 1):
            cell = _cell(sheet, r, column, value)
            if column in formats:
                cell.number_format = formats[column]
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"


def _cell(sheet: Worksheet, row: int, column: int, value: object):
    """Write one value. Scraped text is always stored as text, never as a formula."""
    cell = sheet.cell(row, column)
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"
    else:
        cell.value = value
    return cell


def _style_header(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = HEADER_FILL
    cell.alignment = Alignment(vertical="center")


def _date(text: str) -> datetime:
    return datetime.fromisoformat(text)
