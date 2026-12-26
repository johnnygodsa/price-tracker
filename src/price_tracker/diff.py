"""Pure comparison of one crawl with the stored state, and the checks that can reject it."""

from .config import Site
from .models import Change, Known, Product

MISSES_BEFORE_REMOVAL = 2


def problems(
    site: Site,
    found: int,
    broken: int,
    previous_count: int | None,
    listed_total: int | None,
    accept_drop: bool = False,
) -> list[str]:
    """Reasons to distrust a crawl. Any of them means no changes are recorded."""
    cards = found + broken
    if not cards:
        return ["no products found: check the item selector"]
    issues = []
    missing = 100 * broken / cards
    if missing > site.max_missing_percent:
        issues.append(f"{broken} of {cards} products ({missing:.1f}%) lack required fields")
    if site.total_items:
        if listed_total is None:
            issues.append("the site's item count was not found: check total_items")
        elif cards < listed_total * (1 - site.max_missing_percent / 100):
            issues.append(f"collected {cards} of the {listed_total} items the site lists")
    if previous_count and not accept_drop:
        drop = 100 * (previous_count - found) / previous_count
        if drop > site.max_drop_percent:
            issues.append(f"product count fell {drop:.1f}% ({previous_count} to {found})")
    return issues


def compare(
    known: dict[str, Known],
    current: dict[str, Product],
    unreadable: set[str],
    baseline: bool,
) -> tuple[list[Change], list[Known]]:
    """Return the changes and the products whose stored state must be updated."""
    changes: list[Change] = []
    updates: list[Known] = []
    for key, now in current.items():
        old = known.get(key)
        updates.append(Known(**vars(now)))
        if old is None or not old.active:
            if not baseline:
                changes.append(_change("new", now, new_price=now.price, new_stock=now.stock))
            continue
        if now.price != old.price:
            kind = "price_up" if now.price > old.price else "price_down"
            changes.append(_change(kind, now, old_price=old.price, new_price=now.price))
        if old.stock and now.stock and now.stock != old.stock:
            changes.append(_change("stock", now, old_stock=old.stock, new_stock=now.stock))

    for key, old in known.items():
        if not old.active or key in current or key in unreadable:
            continue
        misses = old.misses + 1
        gone = misses >= MISSES_BEFORE_REMOVAL
        updates.append(Known(**{**vars(old), "misses": misses, "active": not gone}))
        if gone:
            changes.append(_change("removed", old, old_price=old.price, old_stock=old.stock))
    return changes, updates


def _change(kind: str, product: Product, **values) -> Change:
    return Change(kind, product.key, product.name, product.url, product.currency, **values)
