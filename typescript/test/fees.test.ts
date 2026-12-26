import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";
import {
  FeeError,
  type FeeTable,
  _setTable,
  feePerContract,
  kalshiChargesMakers,
  kalshiFee,
  kalshiFeeLevels,
  kalshiMakerFeeTypes,
  kalshiMultipliers,
  kalshiRate,
  polymarketCategories,
  polymarketFee,
  polymarketFeeLevels,
  polymarketMarketTerms,
  polymarketRate,
  polymarketRebate,
  polymarketRebateLevels,
  polymarketRebateShare,
  table,
} from "../src/index";

const here = dirname(fileURLToPath(import.meta.url));
const SHARED = join(here, "..", "..", "fees.json");
const EMBEDDED = join(here, "..", "src", "fees.json");

function firstEffective(venue: "kalshi" | "polymarket"): string {
  return table().venues[venue].schedule[0]!.effective;
}

function dayBefore(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

describe("the table", () => {
  it.skipIf(!existsSync(SHARED))("embedded copy is byte-identical to the shared fees.json", () => {
    expect(readFileSync(EMBEDDED).equals(readFileSync(SHARED))).toBe(true);
    expect(table()).toEqual(JSON.parse(readFileSync(SHARED, "utf8")));
  });

  it("returns a copy", () => {
    const t = table();
    t.venues.kalshi.schedule[0]!.taker = "9";
    expect(kalshiRate()).toBe(0.07);
  });

  it("is sorted by effective date", () => {
    for (const venue of Object.values(table().venues)) {
      const days = venue.schedule.map((e) => e.effective);
      expect(days).toEqual([...days].sort());
      expect(new Set(days).size).toBe(days.length);
    }
  });
});

describe("kalshi", () => {
  it.each([
    [0.5, 1, 0.02], // 0.0175 rounds up to 2 cents
    [0.5, 100, 1.75], // exactly 1.75, no round-up
    [0.5, 10, 0.18], // 0.175
    [0.01, 1, 0.01], // 0.000693
    [0.99, 1, 0.01],
    [0.01, 100, 0.07], // 0.0693
    [0.99, 100, 0.07],
    [0.3, 1, 0.02], // 0.0147
    [0.3, 3, 0.05], // 0.0441
    [0.25, 4, 0.06], // 0.0525
    [0.1, 7, 0.05], // 0.0441
    [0.37, 1000, 16.32], // 16.317
  ])("taker %s x %s = %s", (p, c, fee) => {
    expect(kalshiFee(p, c)).toBe(fee);
  });

  it.each([
    [0.5, 1, 0.01], // 0.004375
    [0.5, 100, 0.44], // 0.4375
    [0.5, 400, 1.75],
    [0.01, 1, 0.01],
    [0.2, 50, 0.14],
  ])("maker %s x %s = %s", (p, c, fee) => {
    expect(kalshiFee(p, c, { maker: true })).toBe(fee);
  });

  it("maker rate is a quarter of taker", () => {
    expect(kalshiRate({ maker: true })).toBe(0.0175);
    expect(kalshiRate()).toBe(0.07);
  });

  it.each([0, 1, "0", "1", "1.00"])("price %s costs nothing", (p) => {
    expect(kalshiFee(p, 100)).toBe(0);
  });

  it("zero contracts cost nothing", () => {
    expect(kalshiFee(0.5, 0)).toBe(0);
    expect(kalshiFeeLevels([])).toBe(0);
  });

  it.each([-0.01, 1.01, 2, "1.5", Number.NaN, Number.POSITIVE_INFINITY, "abc", "", "."])("rejects price %s", (p) => {
    expect(() => kalshiFee(p, 1)).toThrow(FeeError);
  });

  it("rejects bad sizes, rates and types", () => {
    expect(() => kalshiFee(0.5, -1)).toThrow(FeeError);
    expect(() => kalshiFee(0.5, 1, { rate: -0.1 })).toThrow(FeeError);
    expect(() => kalshiFee(true as unknown as number, 1)).toThrow(TypeError);
  });

  it("strings, exponents and floats agree", () => {
    expect(kalshiFee("0.37", "1000")).toBe(16.32);
    expect(kalshiFee("3.7e-1", "1e3")).toBe(16.32);
  });

  it("float noise does not round up", () => {
    // 0.07 * 100 * 0.1 * 0.9 * 100 is 63.00000000000002 in floats; a naive ceil charges 0.64
    expect(kalshiFee(0.1, 100)).toBe(0.63);
    expect(kalshiFee(0.05, 400)).toBe(1.33);
    expect(kalshiFee(0.2, 25)).toBe(0.28);
    expect(kalshiFee(0.2, 50, { maker: true })).toBe(0.14);
    expect(kalshiFee(0.1, 400, { maker: true })).toBe(0.63);
  });

  it("multi-level executions round once", () => {
    expect(
      kalshiFeeLevels([
        [0.01, 1],
        [0.01, 1],
        [0.01, 1],
      ]),
    ).toBe(0.01);
    expect(kalshiFee(0.01, 1) * 3).toBe(0.03);
    expect(
      kalshiFeeLevels([
        [0.5, 1],
        [0.4, 1],
      ]),
    ).toBe(0.04);
    expect(
      kalshiFeeLevels([
        [0.45, 10],
        [0.46, 20],
        [0.48, 5],
      ]),
    ).toBe(0.61);
  });

  it("multiplier and rate override", () => {
    expect(kalshiFee(0.5, 100, { maker: true, multiplier: 0 })).toBe(0);
    expect(kalshiFee(0.5, 100, { maker: true, multiplier: 2 })).toBe(0.88);
    expect(kalshiFee(0.5, 100, { rate: "0.035" })).toBe(0.88);
  });
});

describe("dates", () => {
  it("uses the entry in force", () => {
    const first = firstEffective("kalshi");
    expect(kalshiRate({ asOf: first })).toBe(0.07);
    expect(kalshiRate({ asOf: `${first}T15:30:00Z` })).toBe(0.07);
    expect(kalshiRate({ asOf: new Date("2030-01-01T00:00:00Z") })).toBe(0.07);
    expect(kalshiFee(0.5, 100, { asOf: "2026-11-03" })).toBe(1.75);
  });

  it("refuses a date before the table unless a rate is given", () => {
    const before = dayBefore(firstEffective("kalshi"));
    expect(() => kalshiFee(0.5, 1, { asOf: before })).toThrow(/before/);
    expect(kalshiFee(0.5, 1, { asOf: before, rate: 0.07 })).toBe(0.02);
  });

  it("reads date-times in UTC", () => {
    const first = firstEffective("kalshi");
    // 20:00 the evening before in New York is already the effective day in UTC
    const evening = new Date(`${dayBefore(first)}T20:00:00-04:00`);
    expect(kalshiRate({ asOf: evening })).toBe(0.07);
    expect(() => kalshiRate({ asOf: new Date(evening.getTime() - 5 * 3600_000) })).toThrow(FeeError);
  });

  it("reads offsetless timestamps as UTC in Los Angeles", ({ onTestFinished }) => {
    // Local parsing in Los Angeles would move the first timestamp into July 7 UTC.
    vi.stubEnv("TZ", "America/Los_Angeles");
    onTestFinished(() => {
      vi.unstubAllEnvs();
    });
    expect(() => kalshiRate({ asOf: "2026-07-06T20:00:00" })).toThrow(/before/);
    expect(kalshiRate({ asOf: "2026-07-07T00:00" })).toBe(0.07);
  });

  it("uses the UTC day for timestamps with explicit offsets", () => {
    expect(kalshiRate({ asOf: "2026-07-06T20:00:00-04:00" })).toBe(0.07);
    expect(kalshiRate({ asOf: "2026-07-06T20:00:00.1-0400" })).toBe(0.07);
    expect(() => kalshiRate({ asOf: "2026-07-07T05:29:59.9999999+05:30" })).toThrow(/before/);
    expect(kalshiRate({ asOf: "2026-07-07T05:30+05:30" })).toBe(0.07);
    expect(kalshiRate({ asOf: " 2028-02-29T23:59:59Z " })).toBe(0.07);
  });

  it.each([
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
  ])("rejects invalid date string %s", (asOf) => {
    expect(() => kalshiRate({ asOf })).toThrow(FeeError);
  });

  it("rejects bad dates", () => {
    expect(() => kalshiRate({ asOf: "yesterday" })).toThrow(FeeError);
    expect(() => kalshiRate({ asOf: new Date("nope") })).toThrow(FeeError);
  });

  it("selects among several entries", () => {
    const fake: FeeTable = table();
    fake.venues.kalshi.schedule = [
      { effective: "2025-01-01", taker: "0.07", maker: "0.0175" },
      { effective: "2026-01-01", taker: "0.05", maker: "0" },
    ];
    const prev = _setTable(fake);
    try {
      expect(kalshiFee(0.5, 100, { asOf: "2025-12-31" })).toBe(1.75);
      expect(kalshiFee(0.5, 100, { asOf: "2026-01-01" })).toBe(1.25);
      expect(kalshiFee(0.5, 100)).toBe(1.25);
      expect(kalshiFee(0.5, 100, { maker: true, asOf: "2026-06-01" })).toBe(0);
    } finally {
      _setTable(prev);
    }
  });
});

describe("polymarket", () => {
  it("charges takers by category", () => {
    expect(polymarketFee(0.5, 100, { category: "crypto" })).toBe(1.75);
    expect(polymarketFee(0.5, 100, { category: "sports" })).toBe(1.25);
    expect(polymarketFee(0.5, 100, { category: "Politics" })).toBe(1);
    expect(polymarketFee(0.5, 100, { category: "geopolitics" })).toBe(0);
  });

  it("rounds down to 5 decimals", () => {
    expect(table().venues.polymarket.rounding).toEqual({ increment: "0.00001", direction: "down", scope: "execution" });
    expect(polymarketFee(0.01, 1, { category: "crypto" })).toBe(0.00069); // 0.000693
    expect(polymarketFee(0.33, 3, { category: "finance" })).toBe(0.02653); // 0.026532
    expect(polymarketFee("0.001", 1, { category: "politics" })).toBe(0.00003); // 0.00003996
    expect(polymarketFee("0.0001", 1, { category: "politics" })).toBe(0); // below 0.00001
  });

  it("applies a market rate only to taker fees", () => {
    expect(polymarketFee(0.5, 100, { maker: true, rate: 0.03 })).toBe(0);
    const opts = { maker: true, category: "sports", rate: "0.03" };
    expect(polymarketFeeLevels([[0.5, 50], [0.4, 50]], opts)).toBe(0);
    const asOf = "2026-07-09T23:59:59";
    expect(() => polymarketFee(0.5, 100, { maker: true, rate: 0.03, asOf })).toThrow(/before/);
    expect(polymarketFee(0.5, 100, { rate: 0.03, asOf })).toBe(0.75);
  });

  it("still validates inputs for maker fees", () => {
    expect(() => polymarketFee(0.5, 100, { maker: true, rate: -0.03 })).toThrow(/rate/);
    expect(() => polymarketFee(0.5, -1, { maker: true, rate: 0.03 })).toThrow(/shares/);
  });

  it("prefers the market's own rate", () => {
    expect(polymarketFee(0.5, 100, { rate: 0.03 })).toBe(0.75);
    expect(polymarketFee(0.5, 100, { category: "sports", rate: 0.03 })).toBe(0.75);
  });

  it("reads a Gamma market's fee terms", () => {
    expect(
      polymarketMarketTerms({
        feesEnabled: true,
        feeType: "sports_fees",
        feeSchedule: { exponent: 1, rate: 0.03, takerOnly: true, rebateRate: 0.15 },
      }),
    ).toEqual({ rate: 0.03, rebateShare: 0.15, source: "market" });
    expect(polymarketMarketTerms({ feesEnabled: false })).toEqual({ rate: 0, rebateShare: 0, source: "market" });
    expect(polymarketMarketTerms({ feesEnabled: true, feeType: "politics_fees" })).toEqual({
      rate: 0.04,
      rebateShare: 0.25,
      source: "category",
    });
    const c = polymarketMarketTerms({ feesEnabled: true, feeType: "crypto_fees_v2" });
    expect([c.rate, c.rebateShare]).toEqual([0.07, 0.2]);
    const f = polymarketMarketTerms({ feeType: "finance_prices_fees", feeSchedule: { rate: 0.04 } });
    expect([f.rate, f.rebateShare, f.source]).toEqual([0.04, 0.25, "market"]);
    expect(() => polymarketMarketTerms({ feesEnabled: true })).toThrow(FeeError);
  });

  it("pays makers a rebate", () => {
    expect(polymarketRebate(0.6, 100, { category: "politics" })).toBe(0.24);
    expect(polymarketRebate(0.5, 100, { category: "sports" })).toBe(0.1875);
    expect(polymarketRebate(0.5, 100, { category: "geopolitics" })).toBe(0);
    expect(polymarketRebate(0.5, 100, { category: "combos" })).toBe(0);
    expect(polymarketRebate(0.5, 10, { rate: 0.03, rebateShare: 0.25 })).toBe(0.01875);
    expect(polymarketRebate(0.9, 10, { category: "crypto" })).toBe(polymarketRebate(0.1, 10, { category: "crypto" }));
    expect(
      polymarketRebateLevels(
        [
          [0.5, 10],
          [0.51, 10],
        ],
        { category: "crypto" },
      ),
    ).toBe(0.069986); // 0.20 × 0.07 × 4.999
    expect(polymarketRebateShare("Sports")).toBe(0.15);
    expect(() => polymarketRebate(0.5, 1)).toThrow(FeeError);
    expect(() => polymarketRebate(0.5, 1, { rate: 0.04 })).toThrow(FeeError);
    expect(() => polymarketRebateShare("astrology")).toThrow(FeeError);
  });

  it("has a rebate share for every category", () => {
    const e = table().venues.polymarket.schedule.at(-1)!;
    expect(Object.keys(e.rebate ?? {}).sort()).toEqual(Object.keys(e.taker).sort());
  });

  it("makers pay nothing", () => {
    expect(polymarketFee(0.5, 100, { maker: true })).toBe(0);
    expect(polymarketFee(0.5, 100, { category: "crypto", maker: true })).toBe(0);
    expect(polymarketRate("crypto", { maker: true })).toBe(0);
  });

  it("needs a category or a rate", () => {
    expect(() => polymarketFee(0.5, 1)).toThrow(/category/);
    expect(() => polymarketFee(0.5, 1, { category: "astrology" })).toThrow(/unknown/);
    expect(polymarketFee(0.5, 100, { rate: "0.03" })).toBe(0.75);
  });

  it("levels, bounds and dates", () => {
    expect(
      polymarketFeeLevels(
        [
          [0.5, 10],
          [0.51, 10],
        ],
        { category: "crypto" },
      ),
    ).toBe(0.34993);
    expect(polymarketFee(1, 100, { category: "crypto" })).toBe(0);
    expect(polymarketFee(0, 100, { category: "crypto" })).toBe(0);
    expect(() => polymarketFee(1.2, 1, { category: "crypto" })).toThrow(FeeError);
    expect(polymarketCategories()).toContain("geopolitics");
    expect(() => polymarketFee(0.5, 1, { category: "crypto", asOf: dayBefore(firstEffective("polymarket")) })).toThrow(
      FeeError,
    );
  });
});

describe("kalshi series", () => {
  it("charges makers only on series with maker fees", () => {
    expect(kalshiMakerFeeTypes()).toEqual(["quadratic_with_maker_fees", "quadratic_with_combo_maker_fees"]);
    expect(kalshiChargesMakers("quadratic_with_maker_fees")).toBe(true);
    expect(kalshiChargesMakers("quadratic_with_combo_maker_fees")).toBe(true);
    expect(kalshiChargesMakers("quadratic")).toBe(false);
    expect(kalshiChargesMakers(undefined)).toBe(true);
    expect(kalshiChargesMakers(null)).toBe(true);
    expect(kalshiFee(0.5, 100, { maker: true, feeType: "quadratic_with_maker_fees" })).toBe(0.44);
    expect(kalshiFee(0.5, 100, { maker: true, feeType: "quadratic" })).toBe(0);
    expect(kalshiFee(0.5, 100, { maker: true })).toBe(0.44);
    expect(kalshiFee(0.5, 100, { feeType: "quadratic" })).toBe(1.75);
    expect(
      kalshiFeeLevels(
        [
          [0.5, 50],
          [0.4, 50],
        ],
        { maker: true, feeType: "quadratic" },
      ),
    ).toBe(0);
  });

  it("multipliers", () => {
    expect(kalshiMultipliers("quadratic", 1)).toEqual([1, 0]);
    expect(kalshiMultipliers("quadratic_with_maker_fees", 1)).toEqual([1, 1]);
    expect(kalshiMultipliers("quadratic_with_maker_fees", 0.5)).toEqual([0.5, 0.5]);
    expect(kalshiMultipliers("quadratic", 0)).toEqual([0, 0]);
    expect(kalshiMultipliers()).toEqual([1, 1]);
    const [t, m] = kalshiMultipliers("quadratic_with_maker_fees", 0.5);
    expect(kalshiFee(0.5, 100, { multiplier: t })).toBe(0.88);
    expect(kalshiFee(0.5, 100, { maker: true, multiplier: m })).toBe(0.22);
    expect(() => kalshiMultipliers("quadratic", -1)).toThrow(FeeError);
  });
});

describe("helpers", () => {
  it("feePerContract is unrounded", () => {
    expect(feePerContract(0.5, 0.07)).toBe(0.0175);
    expect(feePerContract("0.01", "0.07")).toBe(0.000693);
  });
});

describe("grid", () => {
  it("matches integer arithmetic on every cent price", () => {
    for (let n = 0; n <= 100; n++) {
      for (const c of [1, 2, 3, 5, 7, 10, 13, 25, 50, 99, 100, 101, 250, 400, 1000, 9999]) {
        // taker: 7 · c · n · (100 − n) / 10^4 cents; maker: 175 · c · n · (100 − n) / 10^6 cents
        const t = BigInt(7 * c * n * (100 - n));
        const m = BigInt(175 * c * n * (100 - n));
        const takerCents = Number((t + 9999n) / 10000n);
        const makerCents = Number((m + 999999n) / 1000000n);
        expect(kalshiFee(n / 100, c)).toBe(takerCents / 100);
        expect(kalshiFee(n / 100, c, { maker: true })).toBe(makerCents / 100);
      }
    }
  });
});
