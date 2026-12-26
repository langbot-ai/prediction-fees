"""Trading fees for Kalshi and Polymarket, computed exactly.

Kalshi charges ``rate · multiplier · C · P · (1 − P)`` per order execution, rounded up to the
next cent, and charges makers only on series whose ``fee_type`` has maker fees; Polymarket
charges ``rate · C · P · (1 − P)`` on takers (the market's own rate, or its category's),
rounded to 5 decimals (0.00001 USDC), and pays makers a rebate of ``share · rate · C · P ·
(1 − P)``. Rates come from a dated schedule (``fees.json``, shipped with the package and
identical to the TypeScript package's copy), so a fee can be computed as of the day a trade
happened.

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
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal
from importlib import resources
from typing import Any

__version__ = "0.2.0"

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


# Use the same ISO subset across Python versions and TypeScript. Only hours and
# minutes affect the UTC day because offsets have whole-minute precision.
_AS_OF = re.compile(
    r"(\d{4}-\d{2}-\d{2})"
    r"(?:T((?:[01]\d|2[0-3]):[0-5]\d)(?::[0-5]\d(?:\.\d+)?)?"
    r"(?:Z|([+-](?:[01]\d|2[0-3])):?([0-5]\d))?)?",
    re.ASCII,
)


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
        match = _AS_OF.fullmatch(as_of.strip())
        if not match:
            raise FeeError(f"as_of is not an ISO date: {as_of!r}")
        day, time, offset_hour, offset_minute = match.groups()
        try:
            if offset_hour is None:
                return date.fromisoformat(day)
            stamp = datetime.fromisoformat(f"{day}T{time}{offset_hour}:{offset_minute}")
            return stamp.astimezone(timezone.utc).date()
        except (ValueError, OverflowError) as exc:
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
            f"no {venue} fee schedule is tabulated before {first} (asked for {day.isoformat()})"
            + ("; pass rate= to price an earlier trade" if venue == "kalshi" else "")
        )
    return chosen


def _round(raw: Decimal, venue: str) -> Decimal:
    """Round to the venue's increment in the venue's direction (Kalshi up to the cent,
    Polymarket down to 0.00001)."""
    rounding = _TABLE["venues"][venue]["rounding"]
    inc = Decimal(rounding["increment"])
    if raw <= 0:
        return Decimal(0).quantize(inc)
    mode = ROUND_FLOOR if rounding.get("direction") == "down" else ROUND_CEILING
    steps = _CTX.divide(raw, inc).to_integral_value(rounding=mode)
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


def kalshi_maker_fee_types() -> tuple[str, ...]:
    """The Kalshi series ``fee_type`` values that charge makers (``GET /series/{ticker}``)."""
    return tuple(_TABLE["venues"]["kalshi"]["series"]["maker_fee_types"])


def kalshi_charges_makers(fee_type: str | None) -> bool:
    """Whether a series with this ``fee_type`` charges makers. ``None`` (unknown) is True, the
    conservative side; ``quadratic`` is False."""
    if fee_type is None:
        return True
    return fee_type.strip() in kalshi_maker_fee_types()


def kalshi_multipliers(
    fee_type: str | None = None, fee_multiplier: Number | None = None
) -> tuple[Decimal, Decimal]:
    """``(taker, maker)`` multipliers of a series from its ``fee_type`` and ``fee_multiplier``.

    >>> kalshi_multipliers("quadratic", 1)
    (Decimal('1'), Decimal('0'))
    >>> kalshi_multipliers("quadratic_with_maker_fees", 0.5)
    (Decimal('0.5'), Decimal('0.5'))
    """
    m = Decimal(1) if fee_multiplier is None else _rate(fee_multiplier, "fee_multiplier")
    return m, (m if kalshi_charges_makers(fee_type) else Decimal(0))


def kalshi_fee_levels(
    levels: Iterable[tuple[Number, Number]],
    *,
    maker: bool = False,
    as_of: AsOf = None,
    multiplier: Number = 1,
    rate: Number | None = None,
    fee_type: str | None = None,
) -> Decimal:
    """Kalshi's fee in dollars on one order execution that filled at several price levels.

    ``levels`` are ``(price, contracts)`` pairs (price in dollars, 0 to 1). The curve is summed
    over the levels first and rounded up to the cent once, as Kalshi does per execution.
    ``rate`` overrides the schedule; ``multiplier`` is the series ``fee_multiplier`` (taker and
    maker). Pass the series ``fee_type`` too and a maker fill on a series without maker fees
    (``quadratic``) costs 0; without it makers are charged."""
    r = _rate(rate) if rate is not None else kalshi_rate(maker=maker, as_of=as_of)
    m = _rate(multiplier, "multiplier")
    if maker and fee_type is not None and not kalshi_charges_makers(fee_type):
        m = Decimal(0)
    raw = _CTX.multiply(_CTX.multiply(r, m), _curve(levels, "contracts"))
    return _round(raw, "kalshi")


def kalshi_fee(
    price: Number,
    contracts: Number,
    *,
    maker: bool = False,
    as_of: AsOf = None,
    multiplier: Number = 1,
    rate: Number | None = None,
    fee_type: str | None = None,
) -> Decimal:
    """Kalshi's fee in dollars on ``contracts`` filled at ``price`` in one execution.

    >>> kalshi_fee("0.50", 100, maker=True)
    Decimal('0.44')
    >>> kalshi_fee("0.50", 100, maker=True, fee_type="quadratic")
    Decimal('0.00')
    """
    return kalshi_fee_levels(
        [(price, contracts)],
        maker=maker,
        as_of=as_of,
        multiplier=multiplier,
        rate=rate,
        fee_type=fee_type,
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


def polymarket_rebate_share(category: str, *, as_of: AsOf = None) -> Decimal:
    """The share of taker fees Polymarket pays back to makers in ``category`` on ``as_of``."""
    entry = _entry("polymarket", as_of)
    shares = entry.get("rebate") or {}
    key = category.strip().lower()
    if key not in shares:
        raise FeeError(
            f"unknown Polymarket category {category!r}; known: {', '.join(shares)} "
            "(or pass rebate_share= with the market's own feeSchedule.rebateRate)"
        )
    return Decimal(shares[key])


def _fee_category(fee_type: Any) -> str | None:
    if not fee_type:
        return None
    head = str(fee_type).strip().lower().split("_", 1)[0]
    return head if head in _entry("polymarket", None)["taker"] else None


def polymarket_market_terms(market: Mapping[str, Any], *, as_of: AsOf = None) -> dict[str, Any]:
    """``{"rate", "rebate_share", "source"}`` of one Gamma ``/markets`` row: its own
    ``feeSchedule`` (``rate``, ``rebateRate``) when present, 0 when ``feesEnabled`` is false,
    else the category its ``feeType`` names (``politics_fees`` → politics). ``source`` is
    "market" or "category". Raises ``FeeError`` when the row says neither.

    >>> polymarket_market_terms({"feesEnabled": True, "feeSchedule": {"rate": 0.03, "rebateRate": 0.15}})
    {'rate': Decimal('0.03'), 'rebate_share': Decimal('0.15'), 'source': 'market'}
    """
    if market.get("feesEnabled") is False:
        return {"rate": Decimal(0), "rebate_share": Decimal(0), "source": "market"}
    cat = _fee_category(market.get("feeType"))
    fs = market.get("feeSchedule")
    fs = fs if isinstance(fs, Mapping) else {}
    share = (
        _rate(fs["rebateRate"], "rebateRate")
        if fs.get("rebateRate") is not None
        else (polymarket_rebate_share(cat, as_of=as_of) if cat else Decimal(0))
    )
    if fs.get("rate") is not None:
        return {"rate": _rate(fs["rate"]), "rebate_share": share, "source": "market"}
    if cat is not None:
        return {
            "rate": polymarket_rate(cat, as_of=as_of),
            "rebate_share": share,
            "source": "category",
        }
    raise FeeError("the market has no feeSchedule and no known feeType: pass category= or rate=")


def polymarket_fee_levels(
    levels: Iterable[tuple[Number, Number]],
    *,
    category: str | None = None,
    maker: bool = False,
    as_of: AsOf = None,
    rate: Number | None = None,
) -> Decimal:
    """Polymarket's fee in USDC on one execution over ``(price, shares)`` levels, rounded to 5
    decimals (down: anything below 0.00001 USDC is 0). The market's ``rate`` overrides the
    category for takers. Makers always use the scheduled maker rate."""
    taker_rate = _rate(rate) if rate is not None else None
    if maker:
        r = Decimal(_entry("polymarket", as_of)["maker"])
    elif taker_rate is not None:
        r = taker_rate
    elif category is None:
        raise FeeError("polymarket fees depend on the market category: pass category= or rate=")
    else:
        r = polymarket_rate(category, as_of=as_of)
    raw = _CTX.multiply(r, _curve(levels, "shares"))
    return _round(raw, "polymarket")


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
    Decimal('1.75000')
    """
    return polymarket_fee_levels(
        [(price, shares)], category=category, maker=maker, as_of=as_of, rate=rate
    )


def polymarket_rebate_levels(
    levels: Iterable[tuple[Number, Number]],
    *,
    category: str | None = None,
    as_of: AsOf = None,
    rate: Number | None = None,
    rebate_share: Number | None = None,
) -> Decimal:
    """The maker rebate in USDC earned by one maker execution over ``(price, shares)`` levels:
    ``rebate_share × rate × Σ C·P·(1−P)``. Each market's daily pool is the rebate share of its
    taker fees, split pro rata by fee-equivalent, so a maker's rebate is exactly the share of
    its own fee-equivalent. Not rounded (it is paid daily in aggregate; the $1 minimum payout
    is not modelled). Give the market's own ``rate`` and ``rebate_share`` (``feeSchedule``) or
    its ``category``."""
    if rate is not None:
        r = _rate(rate)
    elif category is None:
        raise FeeError("polymarket rebates depend on the market: pass category= or rate=")
    else:
        r = polymarket_rate(category, as_of=as_of)
    if rebate_share is not None:
        share = _rate(rebate_share, "rebate_share")
    elif category is None:
        raise FeeError("polymarket rebates depend on the market: pass category= or rebate_share=")
    else:
        share = polymarket_rebate_share(category, as_of=as_of)
    return _CTX.multiply(_CTX.multiply(share, r), _curve(levels, "shares"))


def polymarket_rebate(
    price: Number,
    shares: Number,
    *,
    category: str | None = None,
    as_of: AsOf = None,
    rate: Number | None = None,
    rebate_share: Number | None = None,
) -> Decimal:
    """The maker rebate in USDC on ``shares`` filled at ``price`` in one maker execution.

    >>> polymarket_rebate(0.60, 100, category="politics")
    Decimal('0.240000')
    """
    return polymarket_rebate_levels(
        [(price, shares)], category=category, as_of=as_of, rate=rate, rebate_share=rebate_share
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
    "kalshi_charges_makers",
    "kalshi_fee_levels",
    "kalshi_maker_fee_types",
    "kalshi_multipliers",
    "kalshi_rate",
    "polymarket_categories",
    "polymarket_fee",
    "polymarket_fee_levels",
    "polymarket_market_terms",
    "polymarket_rate",
    "polymarket_rebate",
    "polymarket_rebate_levels",
    "polymarket_rebate_share",
    "table",
]
