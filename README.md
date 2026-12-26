# prediction-fees

Compute Kalshi and Polymarket fees in [Python](python/) or [TypeScript](typescript/) using one [dated schedule](fees.json). Both packages run offline and have no runtime dependencies.

[Try the rounding demo](https://rajthaker.com/fees/) · [PyPI](https://pypi.org/project/prediction-fees/) · [npm](https://www.npmjs.com/package/prediction-fees)

## Why a cent matters

At 10¢ per contract, the modeled taker fee on 100 contracts is exactly 63¢. In JavaScript, `0.07 * 100 * 0.1 * 0.9 * 100` evaluates to `63.00000000000002`. Applying `Math.ceil` would charge 64¢.

Rounding once per independent order also matters. At the same price, 100 separate orders of one contract each cost $1.00 in fees.

[![Demo comparing the 63-cent fee for one 100-contract order to a dollar in fees for 100 independent orders](demo/rounding.png)](https://rajthaker.com/fees/)

## Use it

```sh
pip install prediction-fees
```

```python
from prediction_fees import kalshi_fee, kalshi_fee_levels

kalshi_fee("0.10", 100)                       # Decimal('0.63')
kalshi_fee_levels([("0.10", 75), ("0.11", 25)])  # Decimal('0.65')
```

```sh
npm install prediction-fees
```

```ts
import { kalshiFee, kalshiFeeLevels } from "prediction-fees";

kalshiFee("0.10", 100);                              // 0.63
kalshiFeeLevels([["0.10", 75], ["0.11", 25]]);       // 0.65
```

Prices are in dollars. Pass the price levels of **one execution** together to sum before rounding. Python uses `Decimal` and TypeScript uses fractions backed by `BigInt`. See the [Python examples](python/README.md) and [TypeScript examples](typescript/README.md) for maker fees, series multipliers, market-specific rates and Polymarket rebates.

**Unreleased fixes in this checkout.** The install commands above fetch published packages, which may differ on two points.

- Polymarket maker fees use the scheduled maker rate even when you pass a market `rate`. For 100 shares at $0.50 each with `rate=0.03`, the maker pays zero and the taker pays 0.75 USDC.
- Schedule lookups use the UTC day. Both packages read timestamps without an offset as UTC and reject invalid dates before converting offsets. See the accepted formats for [Python](python/README.md#dates) and [TypeScript](typescript/README.md#dates).

## Check the implementations

Use Python 3.10+ and Node 22.12+ for development. From the repository root, run the following commands in a fresh virtual environment.

```sh
python -m pip install ./python pytest
python -m pytest -q python/tests
npm --prefix typescript ci
npm --prefix typescript run typecheck
npm --prefix typescript test
npm --prefix typescript run build
python scripts/check_parity.py
python scripts/check_rounding.py
```

The [comparison script](scripts/check_parity.py) runs 13,262 cases against the Python source and compiled JavaScript. It covers every cent price from 1¢ through 99¢, five sizes, multiple price levels and all 12 Polymarket categories in this snapshot. The [TypeScript tests](typescript/test/fees.test.ts) also check the Kalshi calculation against an independent integer formula.

[Check the demo](scripts/check_rounding.py) against an independent integer calculation. At each price from 1¢ to 99¢ and each size from 1 to 200 contracts, the script checks both packages, the cost of splitting an order, and the demo’s list of rounding errors. The floating-point expression above overestimates the fee by one cent on 81 of the 19,800 pairs. [Try a second example at 20¢](https://rajthaker.com/fees/?price=20&size=25).

After building, run `python -m http.server 8000 --bind 127.0.0.1` and open [the local demo](http://127.0.0.1:8000/demo/).

## Schedule and limits

The table is a **November 2, 2026 snapshot**. Matching implementations can still disagree with a venue. Kalshi can reconcile rounding across partial fills, and Polymarket can set a rate for an individual market. Check the [source notes and assumptions](fees.json) before relying on an estimate.

To update the snapshot, edit `fees.json` and run `node scripts/sync-table.mjs`. The build checks both embedded copies.

[MIT license](LICENSE)
