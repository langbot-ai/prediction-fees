# prediction-fees

Exact trading fees for Kalshi and Polymarket, from a dated schedule. No dependencies, MIT.
ESM and CommonJS, types included, Node 18+ and browsers.

```bash
npm i prediction-fees
```

The combined maker and market rate example and the timestamp rules below describe
unreleased changes in this checkout. The npm version may differ.

```ts
import { kalshiFee, kalshiFeeLevels, polymarketFee, polymarketRebate } from "prediction-fees";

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

// a series without maker fees (Kalshi GET /series/{ticker} fee_type "quadratic")
kalshiFee(0.5, 100, { maker: true, feeType: "quadratic" }); // 0

polymarketFee(0.5, 100, { category: "crypto" }); // 1.75 USDC
polymarketFee(0.5, 100, { rate: 0.03 }); // 0.75  the market's own feeSchedule.rate
polymarketFee(0.5, 100, { maker: true, rate: 0.03 }); // 0
polymarketRebate(0.6, 100, { category: "politics" }); // 0.24  maker rebate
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

`rate` is 0.07 for takers and 0.0175 for makers. `multiplier` is the series'
`fee_multiplier` and applies to takers and makers (1 for most series; some 0.5, a few 0).
**Makers pay only on series whose `fee_type` charges makers** (`quadratic_with_maker_fees`,
`quadratic_with_combo_maker_fees`); a `quadratic` series charges makers 0. On 2 Nov 2026 that
was 163 of Kalshi's 15,600 series. Read both from Kalshi's public
`GET /trade-api/v2/series/{series_ticker}` (the series is the market ticker up to the first
`-`) and pass them: `feeType: "quadratic"` makes a maker fill cost 0, and
`kalshiMultipliers(feeType, feeMultiplier)` gives the `(taker, maker)` multipliers. Without `feeType` makers are charged (the
conservative side).

**Polymarket.** Takers, per execution:

```
fee = round_down_to_0.00001( rate × Σ C × P × (1 − P) )
```

`rate` is the market's own coefficient: Gamma `GET /markets?id=` returns it as
`feeSchedule.rate` (0 when `feesEnabled` is false), and some older sports markets still carry
0.03. Without it, the category table:

| category | taker coefficient | maker rebate share |
|---|---|---|
| crypto | 0.07 | 0.20 |
| sports | 0.05 | 0.15 |
| economics, culture, weather, other | 0.05 | 0.25 |
| combos | 0.05 | 0 |
| finance, politics, mentions, tech | 0.04 | 0.25 |
| geopolitics | 0 | 0 |

For takers, `rate` overrides the category. Makers pay the scheduled maker rate
(zero in this snapshot), even when a market rate is supplied. The supplied rate must
still be finite and nonnegative. Rebate calculations use the taker rate.

Pass a market coefficient as `rate` or a category name as `category` (case-insensitive).
`polymarketMarketTerms(market)` reads a Gamma row (its `feeSchedule`, else the category its `feeType` names,
e.g. `politics_fees`). Fees are rounded to 5 decimals, down: Polymarket's docs say anything
below 0.00001 USDC rounds to zero.

Makers pay 0 and earn a rebate, `polymarketRebate`:

```
rebate = rebate_share × rate × Σ C × P × (1 − P)
```

Each market's daily rebate pool is its rebate share of the taker fees paid there, split pro rata
by each maker's fee-equivalent, so a maker's rebate is exactly the share of its own
fee-equivalent. Pass the market's `feeSchedule.rebateRate` as `rebateShare` (or a `category`).
The rebate is not rounded (it is paid daily in aggregate) and the $1 minimum payout is not
modelled.

**Edge cases.** A price of exactly 0 or 1 costs nothing (`P × (1 − P)` is 0). A price outside
[0, 1], a negative size or rate, NaN or infinity throws `FeeError` (a `RangeError`). Zero
contracts cost nothing.

## Dates

The table (`fees.json`, bundled into the build and also exported as `prediction-fees/fees.json`)
lists each venue's rates with the date they took effect. Omit `asOf` for the latest entry.
Pass a `Date` or an ISO string for the entry in force on that UTC day. A `Date` already
represents an instant. Pass the string directly to avoid local-time parsing by `new Date()`.

Use `YYYY-MM-DD` for a calendar day. For a timestamp, append `THH:MM` or `THH:MM:SS`.
Seconds can include a fraction (a dot followed by digits). A missing offset or `Z`
means UTC. An explicit `±HH:MM` or `±HHMM` shifts the timestamp to UTC before
schedule selection. For example, `2026-07-06T20:00:00` precedes the first Kalshi
entry, while `2026-07-06T20:00:00-04:00` falls on July 7 UTC.

Surrounding whitespace is ignored. The written date must exist before conversion.
Use years 0001–9999, hours 00–23 and minutes and seconds 00–59. Invalid strings such as
`2026-11-31T00:00:00Z` and `07/08/2026` throw `FeeError`.

A lookup before the first entry throws `FeeError`. An explicit `rate` skips the lookup
for Kalshi fees and Polymarket taker fees. Polymarket maker fees always require a
scheduled rate.

| venue | effective | rates |
|---|---|---|
| Kalshi | 2026-07-07 | taker 0.07, maker 0.0175 |
| Polymarket | 2026-07-10 | the category table above, makers 0 plus the rebate share |

`table()` returns the whole table, sources and notes included.

## What is not certain

Checked on 2026-11-01 (Polymarket and the Kalshi series rule on 2026-11-02):

- Kalshi's taker formula and 0.07 are well established. The maker coefficient 0.0175 and the
  2026-07-07 effective date come from secondary sources quoting Kalshi's fee schedule PDF
  (kalshi.com/docs/kalshi-fee-schedule.pdf), which could not be fetched to confirm.
- Kalshi's API docs describe fees accrued to $0.000001 with a per-order rounding accumulator
  that refunds over-rounding. This library follows the published schedule (round up to the
  cent per execution), so a fill split across several executions may show a cent or two more
  than Kalshi's final charge.
- Polymarket's coefficients and rebate shares are as read from docs.polymarket.com on
  2026-11-02. 2026-07-10 is the date of the last change in the published timeline (sports 0.03
  to 0.05); earlier periods are not tabulated, and a market's own `feeSchedule` can still differ
  from the table (0.03 on some older sports markets), so prefer it. The docs say fees are
  rounded to 5 decimals and that anything below 0.00001 USDC rounds to zero; this library reads
  that as rounding down, which the docs do not state in so many words.
- Not covered: the $1 minimum rebate payout, taker volume rebates, Polymarket US (a separate
  exchange with its own schedule), Kalshi incentive programs and perpetuals.

Corrections with a source are welcome: hello@langbot.ai.

The same table and functions ship for Python as
[`prediction-fees` on PyPI](https://pypi.org/project/prediction-fees/).

## License

MIT. Maintained by [Langbot](https://langbot.ai).
