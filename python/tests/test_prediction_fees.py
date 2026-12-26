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
    assert EMBEDDED.read_bytes() == SHARED.read_bytes(), "run: node scripts/sync-table.mjs"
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


def test_kalshi_makers_pay_only_on_series_with_maker_fees() -> None:
    assert pf.kalshi_maker_fee_types() == (
        "quadratic_with_maker_fees",
        "quadratic_with_combo_maker_fees",
    )
    assert pf.kalshi_charges_makers("quadratic_with_maker_fees")
    assert pf.kalshi_charges_makers("quadratic_with_combo_maker_fees")
    assert not pf.kalshi_charges_makers("quadratic")
    assert pf.kalshi_charges_makers(None)  # unknown: charged, the conservative side
    # 0.0175 * 100 * .25 = 0.4375 -> 0.44 on a maker-fee series, 0 on a quadratic one
    assert pf.kalshi_fee(0.5, 100, maker=True, fee_type="quadratic_with_maker_fees") == D("0.44")
    assert pf.kalshi_fee(0.5, 100, maker=True, fee_type="quadratic") == D("0.00")
    assert pf.kalshi_fee(0.5, 100, maker=True) == D("0.44")  # no fee_type: charged
    # fee_type never touches takers
    assert pf.kalshi_fee(0.5, 100, fee_type="quadratic") == D("1.75")
    assert pf.kalshi_fee_levels([(0.5, 50), (0.4, 50)], maker=True, fee_type="quadratic") == D(
        "0.00"
    )


def test_kalshi_series_multipliers() -> None:
    assert pf.kalshi_multipliers("quadratic", 1) == (D(1), D(0))
    assert pf.kalshi_multipliers("quadratic_with_maker_fees", 1) == (D(1), D(1))
    assert pf.kalshi_multipliers("quadratic_with_maker_fees", 0.5) == (D("0.5"), D("0.5"))
    assert pf.kalshi_multipliers("quadratic", 0) == (D(0), D(0))
    assert pf.kalshi_multipliers(None, None) == (D(1), D(1))
    taker_m, maker_m = pf.kalshi_multipliers("quadratic_with_maker_fees", 0.5)
    # 0.07 * 0.5 * 100 * .25 = 0.875 -> 0.88; maker 0.0175 * 0.5 * 25 = 0.21875 -> 0.22
    assert pf.kalshi_fee(0.5, 100, multiplier=taker_m) == D("0.88")
    assert pf.kalshi_fee(0.5, 100, maker=True, multiplier=maker_m) == D("0.22")
    with pytest.raises(FeeError):
        pf.kalshi_multipliers("quadratic", -1)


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


def test_as_of_timestamp_uses_the_utc_day() -> None:
    with pytest.raises(FeeError, match="before"):
        pf.kalshi_rate(as_of="2026-07-06T20:00:00")
    with pytest.raises(FeeError, match="before"):
        pf.kalshi_rate(as_of=datetime(2026, 7, 6, 20))
    assert pf.kalshi_rate(as_of="2026-07-07T00:00") == D("0.07")
    assert pf.kalshi_rate(as_of="2026-07-06T20:00:00-04:00") == D("0.07")
    assert pf.kalshi_rate(as_of="2026-07-06T20:00:00.1-0400") == D("0.07")
    with pytest.raises(FeeError, match="before"):
        pf.kalshi_rate(as_of="2026-07-07T05:29:59.9999999+05:30")
    assert pf.kalshi_rate(as_of="2026-07-07T05:30+05:30") == D("0.07")
    assert pf.kalshi_rate(as_of=" 2028-02-29T23:59:59Z ") == D("0.07")


@pytest.mark.parametrize(
    "value",
    [
        "2026-11-31T00:00:00Z",
        "2026-11-31T08:00",
        "9999-12-31T23:30-01:00",
        "2026-11-31T00:00:00+05:30",
        "2027-02-29T23:00-04:00",
        "2026-02-30",
        "2026-07-07T24:00",
        "2026-07-07T12:60",
        "2026-07-07T12:00:60",
        "2026-07-07T12:00+00:60",
        "2026-07-07T12:00+24:00",
        "2026-07-07+05:00",
        "2026-07-07X12:00",
        "07/08/2026",
    ],
)
def test_invalid_as_of_strings(value: str) -> None:
    with pytest.raises(FeeError, match="ISO"):
        pf.kalshi_rate(as_of=value)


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
    assert pf.polymarket_fee(0.50, 100, category="crypto") == D("1.75000")
    assert pf.polymarket_fee(0.50, 100, category="sports") == D("1.25000")
    assert pf.polymarket_fee(0.50, 100, category="Politics") == D("1.00000")
    assert pf.polymarket_fee(0.50, 100, category="geopolitics") == D("0.00000")


def test_polymarket_rounds_down_to_five_decimals() -> None:
    assert pf.table()["venues"]["polymarket"]["rounding"] == {
        "increment": "0.00001",
        "direction": "down",
        "scope": "execution",
    }
    # 1 share at 0.01, crypto: 0.07 * 0.0099 = 0.000693 -> 0.00069
    assert pf.polymarket_fee(0.01, 1, category="crypto") == D("0.00069")
    # 3 shares at 0.33, finance: 0.04 * 3 * 0.2211 = 0.026532 -> 0.02653
    assert pf.polymarket_fee(0.33, 3, category="finance") == D("0.02653")
    # below the smallest fee: 0.04 * 1 * 0.001 * 0.999 = 0.00003996 -> 0.00003
    assert pf.polymarket_fee("0.001", 1, category="politics") == D("0.00003")
    # 0.04 * 1 * 0.0001 * 0.9999 = 0.000003999 -> 0 (anything below 0.00001 rounds to zero)
    assert pf.polymarket_fee("0.0001", 1, category="politics") == D("0.00000")


def test_polymarket_makers_pay_nothing() -> None:
    assert pf.polymarket_fee(0.5, 100, maker=True) == D("0.00000")
    assert pf.polymarket_fee(0.5, 100, category="crypto", maker=True) == D("0.00000")
    assert pf.polymarket_rate("crypto", maker=True) == D(0)


def test_polymarket_market_rate_only_overrides_taker_fees() -> None:
    assert pf.polymarket_fee(0.5, 100, maker=True, rate=0.03) == D("0.00000")
    levels = [(0.5, 50), (0.4, 50)]
    assert pf.polymarket_fee_levels(levels, category="sports", maker=True, rate="0.03") == 0
    before = "2026-07-09T23:59:59"
    with pytest.raises(FeeError, match="before"):
        pf.polymarket_fee(0.5, 100, maker=True, rate=0.03, as_of=before)
    assert pf.polymarket_fee(0.5, 100, rate=0.03, as_of=before) == D("0.75000")


def test_polymarket_maker_still_validates_inputs() -> None:
    with pytest.raises(FeeError, match="rate"):
        pf.polymarket_fee(0.5, 100, maker=True, rate=-0.03)
    with pytest.raises(FeeError, match="shares"):
        pf.polymarket_fee(0.5, -1, maker=True, rate=0.03)


def test_polymarket_per_market_rate_beats_the_category() -> None:
    # an older sports market still on 0.03: 0.03 * 100 * 0.25 = 0.75
    assert pf.polymarket_fee(0.5, 100, rate=0.03) == D("0.75000")
    assert pf.polymarket_fee(0.5, 100, category="sports", rate=0.03) == D("0.75000")


def test_polymarket_market_terms_from_gamma() -> None:
    t = pf.polymarket_market_terms(
        {
            "feesEnabled": True,
            "feeType": "sports_fees",
            "feeSchedule": {"exponent": 1, "rate": 0.03, "takerOnly": True, "rebateRate": 0.15},
        }
    )
    assert t == {"rate": D("0.03"), "rebate_share": D("0.15"), "source": "market"}
    assert pf.polymarket_market_terms({"feesEnabled": False}) == {
        "rate": D(0),
        "rebate_share": D(0),
        "source": "market",
    }
    t = pf.polymarket_market_terms({"feesEnabled": True, "feeType": "politics_fees"})
    assert t == {"rate": D("0.04"), "rebate_share": D("0.25"), "source": "category"}
    t = pf.polymarket_market_terms({"feesEnabled": True, "feeType": "crypto_fees_v2"})
    assert (t["rate"], t["rebate_share"]) == (D("0.07"), D("0.20"))
    t = pf.polymarket_market_terms(
        {"feeType": "finance_prices_fees", "feeSchedule": {"rate": 0.04}}
    )
    assert (t["rate"], t["rebate_share"], t["source"]) == (D("0.04"), D("0.25"), "market")
    with pytest.raises(FeeError):
        pf.polymarket_market_terms({"feesEnabled": True})


def test_polymarket_maker_rebate() -> None:
    # politics: 25% x 0.04 x 100 x 0.6 x 0.4 = 0.24
    assert pf.polymarket_rebate(0.60, 100, category="politics") == D("0.24")
    # sports 15% x 0.05 x 100 x 0.25 = 0.1875 (not rounded: paid daily in aggregate)
    assert pf.polymarket_rebate(0.50, 100, category="sports") == D("0.1875")
    assert pf.polymarket_rebate(0.50, 100, category="geopolitics") == 0
    assert pf.polymarket_rebate(0.50, 100, category="combos") == 0
    # the market's own terms
    assert pf.polymarket_rebate(0.5, 10, rate=0.03, rebate_share=0.25) == D("0.01875")
    assert pf.polymarket_rebate(0.9, 10, category="crypto") == pf.polymarket_rebate(
        0.1, 10, category="crypto"
    )
    lv = [(0.50, 10), (0.51, 10)]
    assert pf.polymarket_rebate_levels(lv, category="crypto") == D("0.20") * D("0.07") * (
        D("2.5") + D("2.499")
    )
    assert pf.polymarket_rebate_share("Sports") == D("0.15")
    with pytest.raises(FeeError):
        pf.polymarket_rebate(0.5, 1)
    with pytest.raises(FeeError):
        pf.polymarket_rebate(0.5, 1, rate=0.04)  # rate without a share or a category
    with pytest.raises(FeeError):
        pf.polymarket_rebate_share("astrology")


def test_rebate_shares_cover_every_category() -> None:
    entry = pf.table()["venues"]["polymarket"]["schedule"][-1]
    assert set(entry["rebate"]) == set(entry["taker"])


def test_polymarket_needs_category_or_rate() -> None:
    with pytest.raises(FeeError, match="category"):
        pf.polymarket_fee(0.5, 1)
    with pytest.raises(FeeError, match="unknown"):
        pf.polymarket_fee(0.5, 1, category="astrology")
    assert pf.polymarket_fee(0.5, 100, rate="0.03") == D("0.75000")


def test_polymarket_levels_and_bounds() -> None:
    lv = [(0.50, 10), (0.51, 10)]  # 0.07 * (2.5 + 2.499) = 0.34993, exact at 5 decimals
    assert pf.polymarket_fee_levels(lv, category="crypto") == D("0.34993")
    assert pf.polymarket_fee(1, 100, category="crypto") == D("0.00000")
    assert pf.polymarket_fee(0, 100, category="crypto") == D("0.00000")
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
