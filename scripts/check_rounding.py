"""Check the demo's order grid against an independent integer reference."""

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python" / "src"))
from prediction_fees import kalshi_fee

DAY = "2026-11-02"


def reference(cents: int, size: int) -> int:
    """Ceiling in cents of the snapshot's standard 7% taker formula."""
    quotient, remainder = divmod(7 * size * cents * (100 - cents), 10_000)
    return quotient + int(remainder != 0)


def main():
    if not (ROOT / "typescript/dist/index.js").is_file():
        raise SystemExit("Run npm --prefix typescript run build first.")
    runner = """
    import { kalshiFee } from "./typescript/dist/index.js";
    import { examples, quote } from "./demo/rounding.mjs";
    const grid = [];
    for (let c = 1; c <= 99; c++) {
      for (let n = 1; n <= 200; n++) {
        const { one, split, naive } = quote(kalshiFee, c, n);
        grid.push([c, n, one, split, naive]);
      }
    }
    console.log(JSON.stringify({ grid, examples: examples() }));
    """
    report = json.loads(
        subprocess.check_output(
            ["node", "--input-type=module", "-e", runner], cwd=ROOT, text=True
        )
    )
    bad_rounding = []
    seen = set()
    for c, n, one, split, naive in report["grid"]:
        if not (1 <= c <= 99 and 1 <= n <= 200) or (c, n) in seen:
            raise SystemExit(f"Invalid or duplicate price/size pair {(c, n)}")
        seen.add((c, n))
        price = f"0.{c:02d}"
        py = kalshi_fee(price, n, as_of=DAY) * Decimal(100)
        expected = reference(c, n)
        if py != expected or one != expected:
            raise SystemExit(
                f"{price} × {n}: expected {expected}¢, Python {py}¢, JS {one}¢"
            )
        if split != n * reference(c, 1) or split < one:
            raise SystemExit(f"{price} × {n}: incorrect fee for separate orders")
        if naive != expected:
            if naive != expected + 1:
                raise SystemExit(f"{price} × {n}: unexpected floating-point difference")
            bad_rounding.append([c, n])
    if len(seen) != 99 * 200 or [10, 100] not in bad_rounding:
        raise SystemExit("Incomplete grid or missing 63¢ example")
    if report["examples"] != bad_rounding:
        raise SystemExit(
            "The demo's list of rounding errors disagrees with the reference"
        )
    print(
        f"Python, the JavaScript demo and the integer reference agree on {len(seen):,} pairs."
    )
    print(f"The naive floating-point expression adds 1¢ in {len(bad_rounding)} cases.")


if __name__ == "__main__":
    main()
