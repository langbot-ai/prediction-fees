// Standard taker fee on the demo's fixed 2026-11-02 schedule.
// The controls bound c to 1..99 cents and n to 1..200 contracts.
export function floatCents(c, n) {
  const price = c / 100;
  return 0.07 * n * price * (1 - price) * 100;
}

export function quote(kalshiFee, c, n) {
  const price = (c / 100).toFixed(2);
  const fee = (size) => Math.round(100 * kalshiFee(price, size, { asOf: "2026-11-02" }));
  const js = floatCents(c, n);
  const unit = fee(1);
  return {
    one: fee(n), unit, split: n * unit, js, naive: Math.ceil(js),
    raw: (7 * n * c * (100 - c)) / 10000,
    fee
  };
}

// Find all mismatches for this particular expression, not just the opening example.
export function examples() {
  const pairs = [];
  for (let c = 1; c < 100; c++) {
    for (let n = 1; n <= 200; n++) {
      const numerator = 7 * n * c * (100 - c);
      const exact = Math.floor((numerator + 9999) / 10000);
      if (Math.ceil(floatCents(c, n)) !== exact) pairs.push([c, n]);
    }
  }
  return pairs;
}
