from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

import prediction_fees as pf
from prediction_fees import FeeError

SHARED = Path(__file__).resolve().parents[2] / "fees.json"
EMBEDDED = Path(pf.__file__).with_name("fees.json")

D = Decimal


# ----------------------------------------------------------------------------- the table


def test_embedded_table_is_the_shared_table() -> None:
    if not SHARED.exists():
        pytest.skip("shared fees.json not present (installed from an sdist)")
    assert EMBEDDED.read_bytes() == SHARED.read_bytes(), (
        "run: node packages/prediction-fees/scripts/sync-table.mjs"
    )
    assert pf.table() == json.loads(SHARED.read_text())


def test_table_returns_a_copy() -> None:
    t = pf.table()
    t["venues"]["kalshi"]["schedule"][0]["taker"] = "9"
    assert pf.kalshi_rate() == D("0.07")


def test_schedule_is_sorted_by_effective_date() -> None:
    for venue in pf.table()["venues"].values():
        days = [e["effective"] for e in venue["schedule"]]
        assert days == sorted(days)
        assert len(set(days)) == len(days)


# ----------------------------------------------------------------------------- Kalshi


@pytest.mark.parametrize(
    ("price", "contracts", "fee"),
    [
        (0.50, 1, "0.02"),  # 0.0175 rounds up to 2 cents
        (0.50, 100, "1.75"),  # exactly 1.75, no round-up
        (0.50, 10, "0.18"),  # 0.175
        (0.01, 1, "0.01"),  # 0.000693 rounds up to a cent
        (0.99, 1, "0.01"),
        (0.01, 100, "0.07"),  # 0.0693
        (0.99, 100, "0.07"),
        (0.30, 1, "0.02"),  # 0.0147
        (0.30, 3, "0.05"),  # 0.0441
        (0.25, 4, "0.06"),  # 0.0525
        (0.10, 7, "0.05"),  # 0.0441
        (0.37, 1000, "16.32"),  # 16.317
    ],
)
def test_kalshi_taker(price: float, contracts: int, fee: str) -> None:
    assert pf.kalshi_fee(price, contracts) == D(fee)


@pytest.mark.parametrize(
    ("price", "contracts", "fee"),
    [
        (0.50, 1, "0.01"),  # 0.004375
        (0.50, 100, "0.44"),  # 0.4375
        (0.50, 400, "1.75"),  # exactly 1.75
        (0.01, 1, "0.01"),
        (0.20, 50, "0.14"),  # 0.14 exactly
    ],
)
def test_kalshi_maker(price: float, contracts: int, fee: str) -> None:
    assert pf.kalshi_fee(price, contracts, maker=True) == D(fee)


def test_kalshi_maker_is_quarter_of_taker_before_rounding() -> None:
    assert pf.kalshi_rate(maker=True) * 4 == pf.kalshi_rate()


@pytest.mark.parametrize("price", [0, 1, 0.0, 1.0, "0", "1", D(0), D(1)])
def test_kalshi_zero_at_the_bounds(price: object) -> None:
    assert pf.kalshi_fee(price, 100) == D("0.00")  # type: ignore[arg-type]


def test_zero_contracts_is_zero() -> None:
    assert pf.kalshi_fee(0.5, 0) == D("0.00")
    assert pf.kalshi_fee_levels([]) == D("0.00")


@pytest.mark.parametrize("price", [-0.01, 1.01, 2, "1.5", float("nan"), float("inf")])
def test_price_out_of_range_raises(price: object) -> None:
    with pytest.raises(FeeError):
        pf.kalshi_fee(price, 1)  # type: ignore[arg-type]


def test_bad_inputs() -> None:
    with pytest.raises(FeeError):
        pf.kalshi_fee(0.5, -1)
    with pytest.raises(FeeError):
        pf.kalshi_fee("abc", 1)
    with pytest.raises(TypeError):
        pf.kalshi_fee(True, 1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        pf.kalshi_fee(None, 1)  # type: ignore[arg-type]
    with pytest.raises(FeeError):
        pf.kalshi_fee(0.5, 1, rate=-0.1)


def test_inputs_as_str_and_decimal_match_float() -> None:
    assert pf.kalshi_fee("0.37", "1000") == pf.kalshi_fee(D("0.37"), D(1000)) == D("16.32")


def test_float_noise_does_not_round_up() -> None:
    # In float arithmetic these curves land a hair above a whole cent (0.07 * 100 * 0.1 * 0.9
    # * 100 is 63.00000000000002); a naive ceil would charge one cent too many.
    assert pf.kalshi_fee(0.10, 100) == D("0.63")
    assert pf.kalshi_fee(0.05, 400) == D("1.33")
    assert pf.kalshi_fee(0.20, 25) == D("0.28")
    assert pf.kalshi_fee(0.20, 50, maker=True) == D("0.14")
    assert pf.kalshi_fee(0.10, 400, maker=True) == D("0.63")


def test_multi_level_rounds_once_per_execution() -> None:
    # three 1-contract levels at 0.01: 3 * 0.000693 = 0.002079 -> 0.01 once, not 0.01 three times
    assert pf.kalshi_fee_levels([(0.01, 1), (0.01, 1), (0.01, 1)]) == D("0.01")
    assert pf.kalshi_fee(0.01, 1) * 3 == D("0.03")
    # 0.0175 + 0.0168 = 0.0343 -> 0.04
    assert pf.kalshi_fee_levels([(0.50, 1), (0.40, 1)]) == D("0.04")
    # 3 levels: 10@0.45 (0.17325) + 20@0.46 (0.34776) + 5@0.48 (0.08736) = 0.60837 -> 0.61
    assert pf.kalshi_fee_levels([(0.45, 10), (0.46, 20), (0.48, 5)]) == D("0.61")
    separately = sum(pf.kalshi_fee(p, c) for p, c in [(0.45, 10), (0.46, 20), (0.48, 5)])
    assert separately == D("0.62")


def test_multiplier_and_rate_override() -> None:
    assert pf.kalshi_fee(0.5, 100, maker=True, multiplier=0) == D("0.00")
    assert pf.kalshi_fee(0.5, 100, maker=True, multiplier=2) == D("0.88")  # 0.875
    assert pf.kalshi_fee(0.5, 100, rate="0.035") == D("0.88")


def test_kalshi_returns_cents() -> None:
    assert pf.kalshi_fee(0.5, 100).as_tuple().exponent == -2


# ----------------------------------------------------------------------------- dates


def test_as_of_uses_the_entry_in_force() -> None:
    first = pf.table()["venues"]["kalshi"]["schedule"][0]["effective"]
    day = date.fromisoformat(first)
    assert pf.kalshi_rate(as_of=day) == D("0.07")
    assert pf.kalshi_rate(as_of=first) == D("0.07")
    assert pf.kalshi_rate(as_of=f"{first}T15:30:00Z") == D("0.07")
    assert pf.kalshi_rate(as_of=datetime(2030, 1, 1, tzinfo=timezone.utc)) == D("0.07")
    assert pf.kalshi_fee(0.5, 100, as_of=date(2026, 11, 3)) == D("1.75")


def test_as_of_before_the_table_raises() -> None:
    first = date.fromisoformat(pf.table()["venues"]["kalshi"]["schedule"][0]["effective"])
    with pytest.raises(FeeError, match="before"):
        pf.kalshi_fee(0.5, 1, as_of=first - timedelta(days=1))
    # an explicit rate needs no schedule
    assert pf.kalshi_fee(0.5, 1, as_of=first - timedelta(days=1), rate=0.07) == D("0.02")


def test_as_of_datetime_is_read_in_utc() -> None:
    first = date.fromisoformat(pf.table()["venues"]["kalshi"]["schedule"][0]["effective"])
    # 20:00 the evening before in New York is already the effective day in UTC
    ny = timezone(timedelta(hours=-4))
    evening = datetime(first.year, first.month, first.day, 20, 0, tzinfo=ny) - timedelta(days=1)
    assert pf.kalshi_rate(as_of=evening) == D("0.07")
    with pytest.raises(FeeError):
        pf.kalshi_rate(as_of=evening - timedelta(hours=5))


def test_bad_as_of() -> None:
    with pytest.raises(FeeError):
        pf.kalshi_rate(as_of="yesterday")
    with pytest.raises(TypeError):
        pf.kalshi_rate(as_of=20261101)  # type: ignore[arg-type]


def test_dated_selection_with_two_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    import prediction_fees as mod

    fake = mod.table()
    fake["venues"]["kalshi"]["schedule"] = [
        {"effective": "2025-01-01", "taker": "0.07", "maker": "0.0175"},
        {"effective": "2026-01-01", "taker": "0.05", "maker": "0"},
    ]
    monkeypatch.setattr(mod, "_TABLE", fake)
    assert mod.kalshi_fee(0.5, 100, as_of="2025-12-31") == D("1.75")
    assert mod.kalshi_fee(0.5, 100, as_of="2026-01-01") == D("1.25")
    assert mod.kalshi_fee(0.5, 100) == D("1.25")
    assert mod.kalshi_fee(0.5, 100, maker=True, as_of="2026-06-01") == D("0.00")


# ----------------------------------------------------------------------------- Polymarket


def test_polymarket_taker_by_category() -> None:
    assert pf.polymarket_fee(0.50, 100, category="crypto") == D("1.7500")
    assert pf.polymarket_fee(0.50, 100, category="sports") == D("1.2500")
    assert pf.polymarket_fee(0.50, 100, category="Politics") == D("1.0000")
    assert pf.polymarket_fee(0.50, 100, category="geopolitics") == D("0.0000")


def test_polymarket_rounds_up_to_a_hundredth_of_a_cent() -> None:
    # 1 share at 0.01, crypto: 0.07 * 0.0099 = 0.000693 -> 0.0007
    assert pf.polymarket_fee(0.01, 1, category="crypto") == D("0.0007")
    # 3 shares at 0.33, finance: 0.04 * 3 * 0.2211 = 0.026532 -> 0.0266
    assert pf.polymarket_fee(0.33, 3, category="finance") == D("0.0266")


def test_polymarket_makers_pay_nothing() -> None:
    assert pf.polymarket_fee(0.5, 100, maker=True) == D("0.0000")
    assert pf.polymarket_fee(0.5, 100, category="crypto", maker=True) == D("0.0000")
    assert pf.polymarket_rate("crypto", maker=True) == D(0)


def test_polymarket_needs_category_or_rate() -> None:
    with pytest.raises(FeeError, match="category"):
        pf.polymarket_fee(0.5, 1)
    with pytest.raises(FeeError, match="unknown"):
        pf.polymarket_fee(0.5, 1, category="astrology")
    assert pf.polymarket_fee(0.5, 100, rate="0.03") == D("0.7500")


def test_polymarket_levels_and_bounds() -> None:
    lv = [(0.50, 10), (0.51, 10)]  # 0.07 * (2.5 + 2.499) = 0.34993 -> 0.3500
    assert pf.polymarket_fee_levels(lv, category="crypto") == D("0.3500")
    assert pf.polymarket_fee(1, 100, category="crypto") == D("0.0000")
    assert pf.polymarket_fee(0, 100, category="crypto") == D("0.0000")
    with pytest.raises(FeeError):
        pf.polymarket_fee(1.2, 1, category="crypto")


def test_polymarket_categories_and_dates() -> None:
    cats = pf.polymarket_categories()
    assert "crypto" in cats and "geopolitics" in cats
    first = pf.table()["venues"]["polymarket"]["schedule"][0]["effective"]
    with pytest.raises(FeeError):
        pf.polymarket_fee(
            0.5, 1, category="crypto", as_of=date.fromisoformat(first) - timedelta(days=1)
        )


def test_fee_per_contract_is_unrounded() -> None:
    assert pf.fee_per_contract(0.5, 0.07) == D("0.0175")
    assert pf.fee_per_contract("0.01", "0.07") == D("0.000693")
