from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    url: str
    price: Decimal
    currency: str
    stock: str | None = None


@dataclass(frozen=True)
class Known(Product):
    """A product as stored after the last accepted run."""

    misses: int = 0
    active: bool = True


@dataclass(frozen=True)
class Change:
    kind: str  # new | removed | price_up | price_down | stock
    key: str
    name: str
    url: str
    currency: str
    old_price: Decimal | None = None
    new_price: Decimal | None = None
    old_stock: str | None = None
    new_stock: str | None = None
