# prediction-fees

Exact trading fees for Kalshi and Polymarket, from a dated schedule. No dependencies, MIT.
ESM and CommonJS, types included, Node 18+ and browsers.

```bash
npm i prediction-fees
```

```ts
import { kalshiFee, kalshiFeeLevels, polymarketFee } from "prediction-fees";

kalshiFee(0.5, 100); // 1.75  taker
kalshiFee(0.5, 1); // 0.02  0.0175 rounds up to the cent
kalshiFee(0.5, 100, { maker: true }); // 0.44
kalshiFee(0.5, 100, { asOf: "2026-11-03" });

// one order that walked three levels: summed first, rounded once
kalshiFeeLevels([
  [0.45, 10],
  [0.46, 20],
  [0.48, 5],
]); // 0.61

polymarketFee(0.5, 100, { category: "crypto" }); // 1.75 USDC
polymarketFee(0.5, 100, { category: "politics" }); // 1
polymarketFee(0.5, 100, { maker: true }); // 0
```

Fees come back as numbers of dollars (USDC on Polymarket), already rounded. Prices are in
dollars (0 to 1). Inputs can be numbers or decimal strings (`"0.07"`). The arithmetic is exact
(BigInt fractions), so there is no float error in the round-up: a naive `Math.ceil` charges a
cent too many on, for example, 100 contracts at 0.10.

## The rules

**Kalshi.** Per order execution (one order matched at one time, across however many price
levels it took):

```
fee = round_up_to_cent( rate × multiplier × Σ C × P × (1 − P) )
```

`rate` is 0.07 for takers and 0.0175 for makers. `multiplier` is the series fee multiplier:
1 for most series; many series charge makers nothing (pass `multiplier: 0` for those makers);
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

Makers pay 0. Pass `category` (case-insensitive) or the market's own coefficient as `rate`.

**Edge cases.** A price of exactly 0 or 1 costs nothing (`P × (1 − P)` is 0). A price outside
[0, 1], a negative size or rate, NaN or infinity throws `FeeError` (a `RangeError`). Zero
contracts cost nothing.

## Dates

The table (`fees.json`, bundled into the build and also exported as `prediction-fees/fees.json`)
lists each venue's rates with the date they took effect. `asOf` takes a `Date` (read in UTC) or
an ISO string and picks the entry in force that day; without it you get the latest entry. A date
before the first entry throws `FeeError` rather than guessing; pass `rate` to price an older
trade.

| venue | effective | rates |
|---|---|---|
| Kalshi | 2026-07-07 | taker 0.07, maker 0.0175 |
| Polymarket | 2026-07-10 | the category table above, makers 0 |

`table()` returns the whole table, sources and notes included.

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

The same table and functions ship for Python as
[`prediction-fees` on PyPI](https://pypi.org/project/prediction-fees/).

## License

MIT. Maintained by [Langbot](https://langbot.ai).
