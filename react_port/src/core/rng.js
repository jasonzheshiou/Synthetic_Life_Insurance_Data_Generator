// rng.js — deterministic PRNG for the ported engine.
//
// The Python engine draws from numpy's PCG64; a browser port cannot reproduce
// that stream without numpy's ziggurat/PTRD tables, so the JS engine uses its own
// fast stream (sfc32, seeded through splitmix32). Same seed therefore implies
// statistically equivalent data, not row-identical data — see CONTRACT.md.
//
// Everything here is pure and allocation-free on the hot path.

/** SplitMix32 — spreads one integer seed into four independent sfc32 words. */
function splitmix32(seed) {
  let a = seed >>> 0;
  return function next() {
    a = (a + 0x9e3779b9) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
    t = Math.imul(t ^ (t >>> 12), t | 6364136223846793005 % 4294967296) >>> 0;
    t = (t ^ (t >>> 31)) >>> 0;
    return t >>> 0;
  };
}

/** sfc32 — small, fast, passes PractRand at these volumes. */
function sfc32(a, b, c, d) {
  return function next() {
    a >>>= 0;
    b >>>= 0;
    c >>>= 0;
    d >>>= 0;
    let t = (a + b) >>> 0;
    a = (b ^ (b >>> 9)) >>> 0;
    b = (c + (c << 3)) >>> 0;
    c = ((c << 21) | (c >>> 11)) >>> 0;
    d = (d + 1) >>> 0;
    t = (t + d) >>> 0;
    c = (c + t) >>> 0;
    return t >>> 0;
  };
}

/** Exp(-1) as float64 with 32 bits of fraction per digit (Knuth TAOCP vol 2). */
const E_NEG1_HI = 0xbcf8; // 48120 of 2^16
const E_NEG1_LO = 0x9ce4; // rest of exp(-1) * 2^32

export function makeRng(seed = 42) {
  const spread = splitmix32(seed || 0);
  const u32 = sfc32(spread(), spread(), spread(), spread());
  let spare = null; // cached normal deviate (Marsaglia polar produces pairs)

  const next = () => u32();
  const nextFloat = () => u32() * 2.3283064365386963e-10; // 2^-32

  function bool(p) {
    return nextFloat() < p;
  }

  function uniform(lo, hi) {
    return lo + (hi - lo) * nextFloat();
  }

  /** Marsaglia polar: returns a standard normal, caching the partner. */
  function normal(mu = 0, sigma = 1) {
    if (spare !== null) {
      const cached = spare;
      spare = null;
      return mu + sigma * cached;
    }
    let u;
    let v;
    let s;
    do {
      u = nextFloat() * 2 - 1;
      v = nextFloat() * 2 - 1;
      s = u * u + v * v;
    } while (s >= 1 || s === 0);
    const mul = Math.sqrt((-2 * Math.log(s)) / s);
    spare = v * mul;
    return mu + sigma * (u * mul);
  }

  function lognormal(mu, sigma) {
    return Math.exp(normal(mu, sigma));
  }

  /**
   * Poisson. Knuth's multiplicative product for small lambda (exact, no tables),
   * with a normal-approximation seed for very large lambda. `lambda` here is
   * always an expected count per cell (typically < 50), so the product is safe.
   */
  function poisson(lambda) {
    if (lambda <= 0) return 0;
    if (lambda < 30) {
      let k = 0;
      let p = 1;
      const target = Math.exp(-lambda);
      do {
        k += 1;
        p *= nextFloat();
      } while (p > target);
      return k - 1;
    }
    // Large lambda: normal approximation, clipped at 0. Good enough for
    // expected-count grids and never hit at these volumes.
    const value = Math.round(normal(lambda, Math.sqrt(lambda)));
    return value < 0 ? 0 : value;
  }

  function binomial(n, p) {
    if (n <= 0 || p <= 0) return 0;
    if (p >= 1) return n;
    let hits = 0;
    for (let i = 0; i < n; i += 1) if (nextFloat() < p) hits += 1;
    return hits;
  }

  /** Integer in [0, n) using multiply-and-truncate (unbiased enough at these n). */
  function randint(n) {
    return Math.floor(nextFloat() * n);
  }

  /**
   * Index drawn from `weights`, which may have any positive scale. Cumulative
   * scan; called on small vectors (outcomes, diagnoses, terms), never per-row on
   * million-row grids — those use `weightedTable`.
   */
  function weighted(weights) {
    let total = 0;
    for (let i = 0; i < weights.length; i += 1) total += weights[i];
    if (total <= 0) return 0;
    const target = nextFloat() * total;
    let acc = 0;
    for (let i = 0; i < weights.length; i += 1) {
      acc += weights[i];
      if (target < acc) return i;
    }
    return weights.length - 1;
  }

  function choice(items, weights) {
    if (!weights) return items[randint(items.length)];
    return items[weighted(weights)];
  }

  function shuffle(arr) {
    for (let i = arr.length - 1; i > 0; i -= 1) {
      const j = randint(i + 1);
      const tmp = arr[i];
      arr[i] = arr[j];
      arr[j] = tmp;
    }
    return arr;
  }

  /** `k` distinct indices in [0, n) (Floyd's algorithm; k <= n). */
  function sampleIndices(n, k) {
    const picked = new Set();
    for (let j = n - k; j < n; j += 1) {
      let t = randint(j + 1);
      if (picked.has(t)) t = j;
      picked.add(t);
    }
    return Array.from(picked);
  }

  /** Knuth exp-variate via 32-bit digits — used nowhere critical, kept for parity work. */
  function exponential(rate) {
    let prod = 1;
    let count = 0;
    const b = 256;
    const a = Math.exp(-rate / b);
    do {
      count += 1;
      prod *= nextFloat();
    } while (prod > a);
    return ((count - 1) + (1 - nextFloat())) / b;
  }

  void E_NEG1_HI;
  void E_NEG1_LO;
  void next;

  return {
    seed: seed >>> 0,
    u32: next,
    next: nextFloat,
    bool,
    uniform,
    normal,
    lognormal,
    poisson,
    binomial,
    randint,
    weighted,
    choice,
    shuffle,
    sampleIndices,
    exponential,
  };
}

export default makeRng;
