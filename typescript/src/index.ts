/**
 * Trading fees for Kalshi and Polymarket, computed exactly.
 *
 * Kalshi charges `rate · multiplier · C · P · (1 − P)` per order execution, rounded up to the next
 * cent, and charges makers only on series whose `fee_type` has maker fees; Polymarket charges
 * `rate · C · P · (1 − P)` on takers (the market's own rate, or its category's), rounded to 5
 * decimals (0.00001 USDC), and pays makers a rebate of `share · rate · C · P · (1 − P)`. Rates come
 * from a dated schedule (`fees.json`, identical to the Python package's copy).
 *
 * Arithmetic is exact (decimal fractions held as BigInt), so there is no float error in the
 * round-up: numbers are read through their shortest string form, as `String(0.07)` is "0.07".
 */
import FEES from "./fees.json";

export const VERSION = "0.2.0";

/** A price, size or rate: a number, or a decimal string such as "0.07". */
export type Num = number | string;
/** UTC schedule day. ISO timestamps without an offset are read as UTC. */
export type AsOf = Date | string;
/** One price level of an execution: `[price, size]`. */
export type Level = readonly [Num, Num];

export interface KalshiOptions {
  /** Maker (resting) fill. Default taker. */
  maker?: boolean;
  /** Price at the schedule in force on this day. Default: the latest entry. */
  asOf?: AsOf;
  /** The series `fee_multiplier` (taker and maker): 1 for most series, some 0.5 or 0. */
  multiplier?: Num;
  /** Override the schedule's coefficient. */
  rate?: Num;
  /**
   * The series `fee_type` (`GET /series/{ticker}`). A maker fill on a series without maker fees
   * (`quadratic`) costs 0; without it makers are charged.
   */
  feeType?: string;
}

export interface PolymarketOptions {
  /** The market's category (case-insensitive), e.g. "crypto", "sports", "politics". */
  category?: string;
  /** Maker fill (makers pay 0). */
  maker?: boolean;
  asOf?: AsOf;
  /** The market's `feeSchedule.rate` overrides the category for takers only. */
  rate?: Num;
}

export interface RebateOptions {
  /** The market's category (case-insensitive), for whichever of `rate` / `rebateShare` is not given. */
  category?: string;
  asOf?: AsOf;
  /** The market's own taker coefficient (`feeSchedule.rate`). */
  rate?: Num;
  /** The market's own rebate share (`feeSchedule.rebateRate`). */
  rebateShare?: Num;
}

/** A Polymarket Gamma `/markets` row, the fee fields only. */
export interface GammaMarketFees {
  feesEnabled?: boolean | null;
  feeType?: string | null;
  feeSchedule?: { rate?: Num | null; rebateRate?: Num | null; [k: string]: unknown } | null;
  [k: string]: unknown;
}

export interface MarketTerms {
  rate: number;
  rebateShare: number;
  /** "market": the market's own feeSchedule (or feesEnabled=false); "category": its feeType's table entry. */
  source: "market" | "category";
}

export interface FeeTable {
  schema: number;
  updated: string;
  venues: {
    kalshi: {
      formula: string;
      rounding: { increment: string; direction: string; scope: string };
      series: { source: string; maker_fee_types: string[]; rule: string };
      schedule: Array<{ effective: string; taker: string; maker: string; source?: string; note?: string }>;
    };
    polymarket: {
      formula: string;
      rounding: { increment: string; direction: string; scope: string };
      rebate_formula?: string;
      market?: { source: string; rule: string };
      schedule: Array<{
        effective: string;
        maker: string;
        taker: Record<string, string>;
        rebate?: Record<string, string>;
        source?: string;
        rebate_source?: string;
        note?: string;
      }>;
    };
  };
}

/** An input the schedule cannot price: bad price, unknown category, a date before the table. */
export class FeeError extends RangeError {
  override name = "FeeError";
}

let TABLE: FeeTable = FEES as FeeTable;

/** A copy of the fee table this package ships (the parsed `fees.json`). */
export function table(): FeeTable {
  return JSON.parse(JSON.stringify(TABLE)) as FeeTable;
}

/** Test hook: price against another table. Returns the previous one. */
export function _setTable(next: FeeTable): FeeTable {
  const prev = TABLE;
  TABLE = next;
  return prev;
}

// --------------------------------------------------------------------------- exact decimals

/** `n / 10^s`, exactly. */
interface Dec {
  n: bigint;
  s: number;
}

const DEC_RE = /^([+-])?(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/;

function pow10(k: number): bigint {
  return 10n ** BigInt(k);
}

function parse(value: Num, name: string): Dec {
  let text: string;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new FeeError(`${name} must be finite, got ${value}`);
    text = String(value);
  } else if (typeof value === "string") {
    text = value.trim();
  } else {
    throw new TypeError(`${name} must be a number or a decimal string, not ${typeof value}`);
  }
  const m = DEC_RE.exec(text);
  const whole = m?.[2] ?? "";
  const frac = m?.[3] ?? "";
  if (!m || whole.length + frac.length === 0) throw new FeeError(`${name} is not a number: ${JSON.stringify(value)}`);
  let n = BigInt(whole + frac || "0");
  let s = frac.length - Number(m[4] ?? 0);
  if (s < 0) {
    n *= pow10(-s);
    s = 0;
  }
  if (m[1] === "-") n = -n;
  return { n, s };
}

function align(a: Dec, b: Dec): [bigint, bigint, number] {
  const s = Math.max(a.s, b.s);
  return [a.n * pow10(s - a.s), b.n * pow10(s - b.s), s];
}

function add(a: Dec, b: Dec): Dec {
  const [x, y, s] = align(a, b);
  return { n: x + y, s };
}

function mul(a: Dec, b: Dec): Dec {
  return { n: a.n * b.n, s: a.s + b.s };
}

function cmp(a: Dec, b: Dec): number {
  const [x, y] = align(a, b);
  return x < y ? -1 : x > y ? 1 : 0;
}

const ZERO: Dec = { n: 0n, s: 0 };
const ONE: Dec = { n: 1n, s: 0 };

function toNumber(d: Dec): number {
  return Number(d.n) / 10 ** d.s;
}

function price(value: Num): Dec {
  const p = parse(value, "price");
  if (cmp(p, ZERO) < 0 || cmp(p, ONE) > 0) {
    throw new FeeError(`price must be between 0 and 1 (dollars per contract), got ${JSON.stringify(value)}`);
  }
  return p;
}

function nonNegative(value: Num, name: string): Dec {
  const d = parse(value, name);
  if (d.n < 0n) throw new FeeError(`${name} must be >= 0, got ${JSON.stringify(value)}`);
  return d;
}

function oneMinus(p: Dec): Dec {
  return { n: pow10(p.s) - p.n, s: p.s };
}

/** Σ C·P·(1−P) over the levels of one execution. */
function curve(levels: Iterable<Level>, sizeName: string): Dec {
  let total = ZERO;
  for (const level of levels) {
    const p = price(level[0]);
    const c = nonNegative(level[1], sizeName);
    total = add(total, mul(c, mul(p, oneMinus(p))));
  }
  return total;
}

/**
 * Round `raw` to the venue's increment in the venue's direction (Kalshi up to the cent, Polymarket
 * down to 0.00001); returns the fee as a number of dollars.
 */
function roundFee(raw: Dec, venue: "kalshi" | "polymarket"): number {
  const rounding = TABLE.venues[venue].rounding;
  const inc = parse(rounding.increment, "increment");
  if (raw.n <= 0n) return 0;
  // steps = ceil|floor(raw / inc) = ceil|floor((raw.n · 10^inc.s) / (inc.n · 10^raw.s))
  const num = raw.n * pow10(inc.s);
  const den = inc.n * pow10(raw.s);
  const steps = rounding.direction === "down" ? num / den : (num + den - 1n) / den;
  return toNumber({ n: steps * inc.n, s: inc.s });
}

// --------------------------------------------------------------------------- dates

// Match Python's ISO subset. With whole-minute offsets, seconds cannot change the UTC day.
const AS_OF_RE = /^(\d{4}-\d{2}-\d{2})(?:T((?:[01]\d|2[0-3]):[0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(?:Z|([+-](?:[01]\d|2[0-3])):?([0-5]\d))?)?$/;

function utcDay(d: Date): string {
  const year = d.getUTCFullYear();
  if (!(year >= 1 && year <= 9999)) throw new FeeError("asOf is an invalid Date");
  return d.toISOString().slice(0, 10);
}

function day(asOf: AsOf | undefined): string | undefined {
  if (asOf === undefined) return undefined;
  if (asOf instanceof Date) return utcDay(asOf);
  if (typeof asOf !== "string") throw new TypeError(`asOf must be a Date or an ISO string, not ${typeof asOf}`);

  const match = AS_OF_RE.exec(asOf.trim());
  if (!match) throw new FeeError(`asOf is not an ISO date: ${JSON.stringify(asOf)}`);
  const [, date, time, offsetHour, offsetMinute] = match;
  // Date can normalize November 31 to December 1. Check the written day before shifting it.
  if (utcDay(new Date(`${date}T00:00:00Z`)) !== date) {
    throw new FeeError(`asOf is not an ISO date: ${JSON.stringify(asOf)}`);
  }
  if (offsetHour === undefined) return date;
  return utcDay(new Date(`${date}T${time}${offsetHour}:${offsetMinute}`));
}

function entry<V extends "kalshi" | "polymarket">(
  venue: V,
  asOf: AsOf | undefined,
): FeeTable["venues"][V]["schedule"][number] {
  const schedule = TABLE.venues[venue].schedule as FeeTable["venues"][V]["schedule"];
  const d = day(asOf);
  if (d === undefined) return schedule[schedule.length - 1]!;
  let chosen: FeeTable["venues"][V]["schedule"][number] | undefined;
  for (const e of schedule) if (e.effective <= d) chosen = e;
  if (!chosen) {
    throw new FeeError(
      `no ${venue} fee schedule is tabulated before ${schedule[0]!.effective} (asked for ${d})` +
        (venue === "kalshi" ? "; pass rate to price an earlier trade" : ""),
    );
  }
  return chosen;
}

// --------------------------------------------------------------------------- Kalshi

/** The Kalshi fee coefficient (multiplier 1) in force on `asOf` (default: the latest). */
export function kalshiRate(opts: { maker?: boolean; asOf?: AsOf } = {}): number {
  const e = entry("kalshi", opts.asOf);
  return toNumber(parse(opts.maker ? e.maker : e.taker, "rate"));
}

/** The Kalshi series `fee_type` values that charge makers (`GET /series/{ticker}`). */
export function kalshiMakerFeeTypes(): string[] {
  return [...TABLE.venues.kalshi.series.maker_fee_types];
}

/**
 * Whether a series with this `fee_type` charges makers. `undefined` / `null` (unknown) is true,
 * the conservative side; `quadratic` is false.
 */
export function kalshiChargesMakers(feeType?: string | null): boolean {
  if (feeType === undefined || feeType === null) return true;
  return TABLE.venues.kalshi.series.maker_fee_types.includes(feeType.trim());
}

/**
 * `[taker, maker]` multipliers of a series from its `fee_type` and `fee_multiplier`:
 * `kalshiMultipliers("quadratic", 1)` is `[1, 0]`.
 */
export function kalshiMultipliers(feeType?: string | null, feeMultiplier?: Num | null): [number, number] {
  const m =
    feeMultiplier === undefined || feeMultiplier === null ? 1 : toNumber(nonNegative(feeMultiplier, "fee_multiplier"));
  return [m, kalshiChargesMakers(feeType) ? m : 0];
}

/**
 * Kalshi's fee in dollars on one order execution that filled at several `[price, contracts]`
 * levels. The curve is summed over the levels and rounded up to the cent once.
 */
export function kalshiFeeLevels(levels: Iterable<Level>, opts: KalshiOptions = {}): number {
  let rate: Dec;
  if (opts.rate !== undefined) rate = nonNegative(opts.rate, "rate");
  else {
    const e = entry("kalshi", opts.asOf);
    rate = parse(opts.maker ? e.maker : e.taker, "rate");
  }
  let m = nonNegative(opts.multiplier ?? 1, "multiplier");
  if (opts.maker && opts.feeType !== undefined && !kalshiChargesMakers(opts.feeType)) m = ZERO;
  return roundFee(mul(mul(rate, m), curve(levels, "contracts")), "kalshi");
}

/** Kalshi's fee in dollars on `contracts` filled at `price` in one execution. `kalshiFee(0.5, 100)` is 1.75. */
export function kalshiFee(price: Num, contracts: Num, opts: KalshiOptions = {}): number {
  return kalshiFeeLevels([[price, contracts]], opts);
}

// --------------------------------------------------------------------------- Polymarket

/** The market categories with a taker coefficient in the schedule on `asOf`. */
export function polymarketCategories(asOf?: AsOf): string[] {
  return Object.keys(entry("polymarket", asOf).taker);
}

function polymarketRateDec(category: string, maker: boolean | undefined, asOf: AsOf | undefined): Dec {
  const e = entry("polymarket", asOf);
  if (maker) return parse(e.maker, "rate");
  const key = category.trim().toLowerCase();
  const r = e.taker[key];
  if (r === undefined) {
    throw new FeeError(
      `unknown Polymarket category ${JSON.stringify(category)}; known: ${Object.keys(e.taker).join(", ")} (or pass rate with the market's own coefficient)`,
    );
  }
  return parse(r, "rate");
}

/** The Polymarket fee coefficient for `category` on `asOf` (makers pay 0). */
export function polymarketRate(category: string, opts: { maker?: boolean; asOf?: AsOf } = {}): number {
  return toNumber(polymarketRateDec(category, opts.maker, opts.asOf));
}

/**
 * Polymarket's fee in USDC on one execution over `[price, shares]` levels, rounded to 5 decimals
 * (down: anything below 0.00001 USDC is 0). The market's `rate` overrides the category for takers.
 * Makers always use the scheduled maker rate.
 */
export function polymarketFeeLevels(levels: Iterable<Level>, opts: PolymarketOptions = {}): number {
  let rate: Dec;
  const takerRate = opts.rate === undefined ? undefined : nonNegative(opts.rate, "rate");
  if (opts.maker) rate = parse(entry("polymarket", opts.asOf).maker, "rate");
  else if (takerRate !== undefined) rate = takerRate;
  else if (opts.category === undefined) {
    throw new FeeError("polymarket fees depend on the market category: pass category or rate");
  } else rate = polymarketRateDec(opts.category, false, opts.asOf);
  return roundFee(mul(rate, curve(levels, "shares")), "polymarket");
}

/** Polymarket's fee in USDC on `shares` filled at `price` in one execution. */
export function polymarketFee(price: Num, shares: Num, opts: PolymarketOptions = {}): number {
  return polymarketFeeLevels([[price, shares]], opts);
}

// --------------------------------------------------------------------------- helpers

/** The un-rounded fee of one contract at `price`: `rate · P · (1 − P)`. */
export function feePerContract(p: Num, rate: Num): number {
  const pd = price(p);
  return toNumber(mul(nonNegative(rate, "rate"), mul(pd, oneMinus(pd))));
}

// --------------------------------------------------------------------------- Polymarket rebates

function rebateShareDec(category: string, asOf: AsOf | undefined): Dec {
  const shares = entry("polymarket", asOf).rebate ?? {};
  const key = category.trim().toLowerCase();
  const r = shares[key];
  if (r === undefined) {
    throw new FeeError(
      `unknown Polymarket category ${JSON.stringify(category)}; known: ${Object.keys(shares).join(", ")} (or pass rebateShare with the market's own feeSchedule.rebateRate)`,
    );
  }
  return parse(r, "rebate_share");
}

/** The share of taker fees Polymarket pays back to makers in `category` on `asOf`. */
export function polymarketRebateShare(category: string, opts: { asOf?: AsOf } = {}): number {
  return toNumber(rebateShareDec(category, opts.asOf));
}

function feeCategory(feeType: unknown): string | undefined {
  if (typeof feeType !== "string" || feeType.length === 0) return undefined;
  const head = feeType.trim().toLowerCase().split("_", 1)[0]!;
  return head in entry("polymarket", undefined).taker ? head : undefined;
}

/**
 * The fee terms of one Gamma `/markets` row: its own `feeSchedule` (`rate`, `rebateRate`) when
 * present, 0 when `feesEnabled` is false, else the category its `feeType` names
 * (`politics_fees` → politics). Throws `FeeError` when the row says neither.
 */
export function polymarketMarketTerms(market: GammaMarketFees, opts: { asOf?: AsOf } = {}): MarketTerms {
  if (market.feesEnabled === false) return { rate: 0, rebateShare: 0, source: "market" };
  const cat = feeCategory(market.feeType);
  const fs = market.feeSchedule && typeof market.feeSchedule === "object" ? market.feeSchedule : {};
  const rebateRate = fs.rebateRate;
  const share =
    rebateRate !== undefined && rebateRate !== null
      ? toNumber(nonNegative(rebateRate, "rebateRate"))
      : cat !== undefined
        ? toNumber(rebateShareDec(cat, opts.asOf))
        : 0;
  if (fs.rate !== undefined && fs.rate !== null) {
    return { rate: toNumber(nonNegative(fs.rate, "rate")), rebateShare: share, source: "market" };
  }
  if (cat !== undefined) {
    return { rate: toNumber(polymarketRateDec(cat, false, opts.asOf)), rebateShare: share, source: "category" };
  }
  throw new FeeError("the market has no feeSchedule and no known feeType: pass category or rate");
}

/**
 * The maker rebate in USDC earned by one maker execution over `[price, shares]` levels:
 * `rebateShare × rate × Σ C·P·(1−P)`. Each market's daily pool is the rebate share of its taker
 * fees, split pro rata by fee-equivalent, so a maker's rebate is exactly the share of its own
 * fee-equivalent. Not rounded (paid daily in aggregate; the $1 minimum payout is not modelled).
 */
export function polymarketRebateLevels(levels: Iterable<Level>, opts: RebateOptions = {}): number {
  let rate: Dec;
  if (opts.rate !== undefined) rate = nonNegative(opts.rate, "rate");
  else if (opts.category === undefined) {
    throw new FeeError("polymarket rebates depend on the market: pass category or rate");
  } else rate = polymarketRateDec(opts.category, false, opts.asOf);
  let share: Dec;
  if (opts.rebateShare !== undefined) share = nonNegative(opts.rebateShare, "rebate_share");
  else if (opts.category === undefined) {
    throw new FeeError("polymarket rebates depend on the market: pass category or rebateShare");
  } else share = rebateShareDec(opts.category, opts.asOf);
  return toNumber(mul(mul(share, rate), curve(levels, "shares")));
}

/** The maker rebate in USDC on `shares` filled at `price` in one maker execution. */
export function polymarketRebate(price: Num, shares: Num, opts: RebateOptions = {}): number {
  return polymarketRebateLevels([[price, shares]], opts);
}
