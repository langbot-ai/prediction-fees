"""Run the same fixtures through the checked-out Python and compiled JS libraries."""

import json
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python" / "src"))
import prediction_fees as fees

FUNCTIONS = {
    "kalshiFeeLevels": fees.kalshi_fee_levels,
    "polymarketFeeLevels": fees.polymarket_fee_levels,
    "polymarketRebateLevels": fees.polymarket_rebate_levels,
}
RUNNER = """
import { readFileSync } from "node:fs";
import * as fees from "./typescript/dist/index.js";
const cases = JSON.parse(readFileSync(0, "utf8"));
const results = cases.map(([name, levels, options]) => fees[name](levels, options));
process.stdout.write(JSON.stringify(results));
"""


def fixtures():
    categories = fees.polymarket_categories()
    for cents in range(1, 100):
        price = f"0.{cents:02}"
        for count in (1, 3, 17, 100, 999):
            levels = [(price, count)]
            for maker in (False, True):
                yield "kalshiFeeLevels", levels, {"maker": maker}
            for category in categories:
                yield "polymarketFeeLevels", levels, {"category": category}
                yield "polymarketRebateLevels", levels, {"category": category}
        # Vary the order size and round once across both levels.
        if cents < 99:
            levels = [(price, 4), (f"0.{cents + 1:02}", 7)]
            yield "kalshiFeeLevels", levels, {}
            yield "polymarketFeeLevels", levels, {"category": "politics"}
            yield "polymarketFeeLevels", levels, {"maker": True, "category": "sports"}
            yield "polymarketRebateLevels", levels, {"category": "finance"}


def main():
    if not (ROOT / "typescript/dist/index.js").is_file():
        raise SystemExit("Run npm --prefix typescript run build first.")
    cases = list(fixtures())
    run = subprocess.run(
        ["node", "--input-type=module", "-e", RUNNER],
        cwd=ROOT,
        check=False,
        input=json.dumps(cases),
        capture_output=True,
        text=True,
    )
    if run.returncode:
        raise SystemExit(run.stderr)
    # Look at the numbers a JS caller would actually serialize.
    answers = json.loads(run.stdout, parse_float=Decimal, parse_int=Decimal)
    counts = Counter()
    for (name, levels, options), actual in zip(cases, answers, strict=True):
        expected = FUNCTIONS[name](levels, **options)
        if expected != actual:
            raise SystemExit(f"{name} {levels} {options}: Python {expected}, JS {actual}")
        counts[name] += 1
    for name, n in counts.items():
        print(f"{name}: {n:,}")
    print(f"Python and JavaScript agree on {len(cases):,} cases.")


if __name__ == "__main__":
    main()
