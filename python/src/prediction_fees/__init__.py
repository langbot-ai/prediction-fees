"""Trading fees for Kalshi and Polymarket, computed exactly.

Kalshi charges ``rate · multiplier · C · P · (1 − P)`` per order execution, rounded up to the
next cent; Polymarket charges ``rate · C · P · (1 − P)`` on takers, rounded up to 0.0001 USDC.
Rates come from a dated schedule (``fees.json``, shipped with the package and identical to the
TypeScript package's copy), so a fee can be computed as of the day a trade happened.

All arithmetic is decimal: floats are read through their shortest repr (``0.07`` is exactly
``Decimal("0.07")``), so there is no float error to work around in the round-up.

>>> kalshi_fee(0.50, 100)
Decimal('1.75')
>>> kalshi_fee(0.50, 1)
Decimal('0.02')
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timezone
from decimal import ROUND_CEILING, Context, Decimal
from importlib import resources
from typing import Any

__version__ = "0.1.0"

Number = int | float | str | Decimal
AsOf = date | datetime | str | None

_CTX = Context(prec=60)


class FeeError(ValueError):
    """An input the fee schedule cannot price (bad price, unknown category, date before the table)."""


def _load() -> dict[str, Any]:
    with resources.files(__package__).joinpath("fees.json").open("rb") as fh:
        return json.load(fh)


_TABLE: dict[str, Any] = _load()


def table() -> dict[str, Any]:
    """A copy of the fee table this package ships (the parsed ``fees.json``)."""
    return copy.deepcopy(_TABLE)


# ----------------------------------------------------------------------------- inputs


def _dec(value: Number, name: str) -> Decimal:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number, not bool")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, int):
        d = Decimal(value)
    elif isinstance(value, float):
        d = Decimal(repr(value))
    elif isinstance(value, str):
        try:
            d = Decimal(value.strip())
        except ArithmeticError as exc:
            raise FeeError(f"{name} is not a number: {value!r}") from exc
    else:
        raise TypeError(f"{name} must be int, float, str or Decimal, not {type(value).__name__}")
    if not d.is_finite():
        raise FeeError(f"{name} must be finite, got {value!r}")
    return d


def _price(value: Number) -> Decimal:
    p = _dec(value, "price")
    if p < 0 or p > 1:
        raise FeeError(f"price must be between 0 and 1 (dollars per contract), got {value!r}")
    return p


def _size(value: Number, name: str) -> Decimal:
    c = _dec(value, name)
    if c < 0:
        raise FeeError(f"{name} must be >= 0, got {value!r}")
    return c


def _rate(value: Number, name: str = "rate") -> Decimal:
    r = _dec(value, name)
    if r < 0:
        raise FeeError(f"{name} must be >= 0, got {value!r}")
    return r


def _day(as_of: AsOf) -> date | None:
    if as_of is None:
        return None
    if isinstance(as_of, datetime):
        if as_of.tzinfo is not None:
            as_of = as_of.astimezone(timezone.utc)
        return as_of.date()
    if isinstance(as_of, date):
        return as_of
    if isinstance(as_of, str):
        s = as_of.strip()
        try:
            if len(s) == 10:
                return date.fromisoformat(s)
            return _day(datetime.fromisoformat(s.replace("Z", "+00:00")))
        except ValueError as exc:
            raise FeeError(f"as_of is not an ISO date: {as_of!r}") from exc
    raise TypeError(
        f"as_of must be a date, datetime, ISO string or None, not {type(as_of).__name__}"
    )


def _entry(venue: str, as_of: AsOf) -> Mapping[str, Any]:
    schedule = _TABLE["venues"][venue]["schedule"]
    day = _day(as_of)
    if day is None:
        return schedule[-1]
    chosen = None
    for entry in schedule:
        if date.fromisoformat(entry["effective"]) <= day:
            chosen = entry
    if chosen is None:
        first = schedule[0]["effective"]
        raise FeeError(
            f"no {venue} fee schedule is tabulated before {first} (asked for {day.isoformat()}); "
            "pass rate= to price an earlier trade"
        )
    return chosen


def _round_up(raw: Decimal, venue: str) -> Decimal:
    inc = Decimal(_TABLE["venues"][venue]["rounding"]["increment"])
    if raw <= 0:
        return Decimal(0).quantize(inc)
    steps = _CTX.divide(raw, inc).to_integral_value(rounding=ROUND_CEILING)
    return _CTX.multiply(steps, inc).quantize(inc)


def _curve(levels: Iterable[tuple[Number, Number]], size_name: str) -> Decimal:
    """Σ C·P·(1−P) over the levels of one execution, exactly."""
    total = Decimal(0)
    for level in levels:
        price, size = level
        p = _price(price)
        c = _size(size, size_name)
        total = _CTX.add(total, _CTX.multiply(c, _CTX.multiply(p, 1 - p)))
    return total


# ----------------------------------------------------------------------------- Kalshi


def kalshi_rate(*, maker: bool = False, as_of: AsOf = None) -> Decimal:
    """The Kalshi fee coefficient (multiplier 1) in force on ``as_of`` (default: the latest)."""
    return Decimal(_entry("kalshi", as_of)["maker" if maker else "taker"])


def kalshi_fee_levels(
    levels: Iterable[tuple[Number, Number]],
    *,
    maker: bool = False,
    as_of: AsOf = None,
    multiplier: Number = 1,
    rate: Number | None = None,
) -> Decimal:
    """Kalshi's fee in dollars on one order execution that filled at several price levels.

    ``levels`` are ``(price, contracts)`` pairs (price in dollars, 0 to 1). The curve is summed
    over the levels first and rounded up to the cent once, as Kalshi does per execution.
    ``rate`` overrides the schedule; ``multiplier`` is the series fee multiplier (1 for most
    series, 0 for makers on series without maker fees, 2 for combo makers)."""
    r = _rate(rate) if rate is not None else kalshi_rate(maker=maker, as_of=as_of)
    m = _rate(multiplier, "multiplier")
    raw = _CTX.multiply(_CTX.multiply(r, m), _curve(levels, "contracts"))
    return _round_up(raw, "kalshi")


def kalshi_fee(
    price: Number,
    contracts: Number,
    *,
    maker: bool = False,
    as_of: AsOf = None,
    multiplier: Number = 1,
    rate: Number | None = None,
) -> Decimal:
    """Kalshi's fee in dollars on ``contracts`` filled at ``price`` in one execution.

    >>> kalshi_fee("0.50", 100, maker=True)
    Decimal('0.44')
    """
    return kalshi_fee_levels(
        [(price, contracts)], maker=maker, as_of=as_of, multiplier=multiplier, rate=rate
    )


# ----------------------------------------------------------------------------- Polymarket


def polymarket_categories(as_of: AsOf = None) -> tuple[str, ...]:
    """The market categories with a taker coefficient in the schedule on ``as_of``."""
    return tuple(_entry("polymarket", as_of)["taker"])


def polymarket_rate(category: str, *, maker: bool = False, as_of: AsOf = None) -> Decimal:
    """The Polymarket fee coefficient for ``category`` on ``as_of`` (makers pay 0)."""
    entry = _entry("polymarket", as_of)
    if maker:
        return Decimal(entry["maker"])
    taker = entry["taker"]
    key = category.strip().lower()
    if key not in taker:
        raise FeeError(
            f"unknown Polymarket category {category!r}; known: {', '.join(taker)} "
            "(or pass rate= with the market's own coefficient)"
        )
    return Decimal(taker[key])


def polymarket_fee_levels(
    levels: Iterable[tuple[Number, Number]],
    *,
    category: str | None = None,
    maker: bool = False,
    as_of: AsOf = None,
    rate: Number | None = None,
) -> Decimal:
    """Polymarket's fee in USDC on one execution over ``(price, shares)`` levels, rounded up to
    0.0001. Give the market's ``category`` or its coefficient as ``rate``."""
    if rate is not None:
        r = _rate(rate)
    elif maker:
        r = Decimal(_entry("polymarket", as_of)["maker"])
    elif category is None:
        raise FeeError("polymarket fees depend on the market category: pass category= or rate=")
    else:
        r = polymarket_rate(category, as_of=as_of)
    raw = _CTX.multiply(r, _curve(levels, "shares"))
    return _round_up(raw, "polymarket")


def polymarket_fee(
    price: Number,
    shares: Number,
    *,
    category: str | None = None,
    maker: bool = False,
    as_of: AsOf = None,
    rate: Number | None = None,
) -> Decimal:
    """Polymarket's fee in USDC on ``shares`` filled at ``price`` in one execution.

    >>> polymarket_fee(0.50, 100, category="crypto")
    Decimal('1.7500')
    """
    return polymarket_fee_levels(
        [(price, shares)], category=category, maker=maker, as_of=as_of, rate=rate
    )


# ----------------------------------------------------------------------------- helpers


def fee_per_contract(price: Number, rate: Number) -> Decimal:
    """The un-rounded fee of one contract at ``price``: ``rate · P · (1 − P)``."""
    p = _price(price)
    return _CTX.multiply(_rate(rate), _CTX.multiply(p, 1 - p))


__all__ = [
    "FeeError",
    "__version__",
    "fee_per_contract",
    "kalshi_fee",
    "kalshi_fee_levels",
    "kalshi_rate",
    "polymarket_categories",
    "polymarket_fee",
    "polymarket_fee_levels",
    "polymarket_rate",
    "table",
]
