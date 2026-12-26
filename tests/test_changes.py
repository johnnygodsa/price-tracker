from decimal import Decimal

from conftest import product

from price_tracker.report import write_report


def kinds(result):
    return sorted((c.kind, c.name) for c in result.changes)


def test_first_run_is_a_baseline(run):
    result = run()
    assert (result.status, result.products, result.pages, result.changes) == ("ok", 10, 3, [])


def test_new_price_and_stock_changes(shop, run):
    run()
    shop.products[0] = product("Item 1", "$12.50")
    shop.products[1] = product("Item 2", "$7.99")
    shop.products[2] = product("Item 3", stock=False)
    shop.products.append(product("Item 11"))
    result = run()
    assert kinds(result) == [
        ("new", "Item 11"),
        ("price_down", "Item 2"),
        ("price_up", "Item 1"),
        ("stock", "Item 3"),
    ]
    up = next(c for c in result.changes if c.kind == "price_up")
    assert (up.old_price, up.new_price) == (Decimal("10.00"), Decimal("12.50"))


def test_removed_only_after_two_consecutive_misses(shop, run):
    run()
    gone = shop.products.pop()
    assert run().changes == []
    shop.products.append(gone)
    assert run().changes == []  # seen again, so the count restarts
    shop.products.pop()
    assert run().changes == []
    assert kinds(run()) == [("removed", "Item 10")]
    assert run().changes == []
    shop.products.append(gone)
    assert kinds(run()) == [("new", "Item 10")]


def test_redesign_is_rejected_and_keeps_the_data(shop, run, store):
    run()
    shop.redesigned = True
    for _ in range(3):
        result = run()
        assert result.status == "suspicious"
        assert "lack required fields" in result.note
        assert result.changes == []
    assert len(store.known("demo-store")) == 10
    shop.redesigned = False
    assert run().changes == []


def test_count_drop_is_rejected_unless_accepted(shop, run):
    run()
    del shop.products[5:]
    result = run()
    assert result.status == "suspicious" and "fell 50.0%" in result.note
    assert run(accept_drop=True).status == "ok"
    assert len(run().changes) == 5  # the second accepted miss confirms the removals


def test_unreadable_product_is_not_treated_as_removed(shop, run):
    run()
    shop.products[0] = product("Item 1", "Call for price")
    loose = {"max_missing_percent": 20}
    assert run(loose).changes == []
    assert run(loose).changes == []


def test_listed_total_must_be_reached(run):
    result = run({"next_page": "a.nothing"})
    assert result.status == "suspicious"
    assert "4 of the 10 items" in result.note


def test_currency_switch_is_not_reported_as_price_changes(shop, run):
    run()
    shop.products = [product(p["name"], "€9,00") for p in shop.products]
    assert run().status == "suspicious"


def test_report(shop, run, store, tmp_path):
    from openpyxl import load_workbook

    shop.products[0] = product('=HYPERLINK("http://example.com")')
    run()
    shop.products[1] = product("Item 2", "$8.00")
    run()
    book = load_workbook(write_report(store, tmp_path / "report.xlsx"))
    assert book.sheetnames == ["Changes", "Current prices", "Price history", "Run log"]
    changes = book["Changes"]
    assert [changes.cell(2, c).value for c in (3, 5, 6, 7)] == ["Price down", 10, 8, -2]
    assert changes["A2"].is_date
    assert changes.freeze_panes == "A2" and changes.auto_filter.ref == "A1:L2"
    names = [c for c in book["Current prices"]["B"] if str(c.value).startswith("=")]
    assert [c.data_type for c in names] == ["s"]
    assert len(book["Price history"]._charts) == 1
    assert book["Run log"]["E2"].value == "ok"
    fonts = {(c.font.name, c.font.scheme) for sheet in book for row in sheet for c in row}
    assert fonts == {("Calibri", None)}
