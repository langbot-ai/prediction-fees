# prediction-fees

Exact trading fees for Kalshi and Polymarket, from a dated schedule. No dependencies, MIT.

```bash
pip install prediction-fees
```

```python
from prediction_fees import kalshi_fee, kalshi_fee_levels, polymarket_fee

kalshi_fee(0.50, 100)  # Decimal('1.75')  taker
kalshi_fee(0.50, 1)  # Decimal('0.02')  0.0175 rounds up to the cent
kalshi_fee(0.50, 100, maker=True)  # Decimal('0.44')
kalshi_fee(0.50, 100, as_of="2026-11-03")

# one order that walked three levels: summed first, rounded once
kalshi_fee_levels([(0.45, 10), (0.46, 20), (0.48, 5)])  # Decimal('0.61')

polymarket_fee(0.50, 100, category="crypto")  # Decimal('1.7500') USDC
polymarket_fee(0.50, 100, category="politics")  # Decimal('1.0000')
polymarket_fee(0.50, 100, maker=True)  # Decimal('0.0000')
```

Every function returns a `Decimal`. Prices are in dollars (0 to 1). Inputs can be `int`,
`float`, `str` or `Decimal`; floats are read through their shortest repr, so `0.07` is exactly
`0.07` and there is no float error in the round-up (a naive `math.ceil` charges a cent too many
on, for example, 100 contracts at 0.10).

## The rules

**Kalshi.** Per order execution (one order matched at one time, across however many price
levels it took):

```
fee = round_up_to_cent( rate × multiplier × Σ C × P × (1 − P) )
```

`rate` is 0.07 for takers and 0.0175 for makers. `multiplier` is the series fee multiplier:
1 for most series; many series charge makers nothing (pass `multiplier=0` for those makers);
combos carry maker multiplier 2. The library does not know which series is which: read the
series' fee type and multiplier from Kalshi's API (`GET /series_fee_changes` lists changes)
and pass the multiplier.

**Polymarket.** Takers only, per execution:

```
fee = round_up_to_0.0001( rate[category] × Σ C × P × (1 − P) )
```

| category | taker coefficient |
|---|---|
| crypto | 0.07 |
| sports, economics, culture, weather, other, combos | 0.05 |
| finance, politics, mentions, tech | 0.04 |
| geopolitics | 0 |

Makers pay 0. Pass `category=` (case-insensitive) or the market's own coefficient as `rate=`.

**Edge cases.** A price of exactly 0 or 1 costs nothing (`P × (1 − P)` is 0). A price outside
[0, 1], a negative size or rate, NaN or infinity raises `FeeError` (a `ValueError`). Zero
contracts cost nothing.

## Dates

The table (`fees.json`, shipped inside the package) lists each venue's rates with the date they
took effect. `as_of=` takes a `date`, a `datetime` (read in UTC) or an ISO string and picks the
entry in force that day; without it you get the latest entry. A date before the first entry
raises `FeeError` rather than guessing; pass `rate=` to price an older trade.

| venue | effective | rates |
|---|---|---|
| Kalshi | 2026-07-07 | taker 0.07, maker 0.0175 |
| Polymarket | 2026-07-10 | the category table above, makers 0 |

`prediction_fees.table()` returns the whole table, sources and notes included.

## What is not certain

Checked on 2026-11-01:

- Kalshi's taker formula and 0.07 are well established. The maker coefficient 0.0175 and the
  2026-07-07 effective date come from secondary sources quoting Kalshi's fee schedule PDF
  (kalshi.com/docs/kalshi-fee-schedule.pdf), which could not be fetched to confirm.
- Kalshi's API docs describe fees accrued to $0.000001 with a per-order rounding accumulator
  that refunds over-rounding. This library follows the published schedule (round up to the
  cent per execution), so a fill split across several executions may show a cent or two more
  than Kalshi's final charge.
- Polymarket's coefficients are as read from docs.polymarket.com on 2026-11-01. 2026-07-10 is
  the date of the last change in the published timeline (sports 0.03 to 0.05); earlier periods
  are not tabulated. Round-up to 0.0001 USDC is an assumption, not confirmed in Polymarket's
  docs.
- Not covered: Polymarket maker rebates and taker volume rebates (paid separately), Polymarket
  US (a separate exchange with its own schedule), Kalshi incentive programs and perpetuals.

Corrections with a source are welcome: hello@langbot.ai.

The same table and functions ship for JavaScript/TypeScript as
[`prediction-fees` on npm](https://www.npmjs.com/package/prediction-fees).

## License

MIT. Maintained by [Langbot](https://langbot.ai).
