// date.js — civil date arithmetic on ISO 'YYYY-MM-DD' strings.
//
// Deliberately timezone-free: JavaScript's Date shifts with the host timezone,
// which would silently move claim dates for a user outside AEST. These routines
// are Howard Hinnant's civil-calendar algorithms (days since 1970-01-01), so
// every computation matches Python's `datetime.date` exactly.

const epochOffset = 719468; // days from 0000-03-01 to 1970-01-01 (Hinnant)

export function daysFromCivil(y, m, d) {
  const yy = y - (m <= 2 ? 1 : 0);
  const era = Math.floor((yy >= 0 ? yy : yy - 399) / 400);
  const yoe = yy - era * 400; // [0, 399]
  const doy = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + d - 1; // [0, 365]
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy; // [0, 146096]
  return era * 146097 + doe - epochOffset;
}

export function civilFromDays(z0) {
  const z = z0 + epochOffset;
  const era = Math.floor((z >= 0 ? z : z - 146096) / 146097);
  const doe = z - era * 146097; // [0, 146096]
  const yoe = Math.floor(
    (doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365,
  );
  const y = yoe + era * 400;
  const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100)); // [0, 365]
  const mp = Math.floor((5 * doy + 2) / 153); // [0, 11]
  const d = doy - Math.floor((153 * mp + 2) / 5) + 1; // [1, 31]
  const m = mp + (mp < 10 ? 3 : -9); // [1, 12]
  return { y: y + (m <= 2 ? 1 : 0), m, d };
}

const pad = (n, w = 2) => String(n).padStart(w, "0");

/** Last day of month `m` in year `y`. */
export function lastDayOfMonth(y, m) {
  const firstNext = m === 12 ? daysFromCivil(y + 1, 1, 1) : daysFromCivil(y, m + 1, 1);
  return firstNext - daysFromCivil(y, m, 1);
}

/** 'YYYY-MM-DD' (or datetime text) -> days since 1970-01-01; null passes through. */
export function days(iso) {
  if (iso === null || iso === undefined || iso === "") return null;
  if (typeof iso === "number") return Math.floor(iso);
  const text = String(iso).slice(0, 10);
  const parts = text.split("-");
  if (parts.length !== 3) return null;
  const [y, m, d] = parts.map(Number);
  if (!Number.isFinite(y) || !Number.isFinite(m) || !Number.isFinite(d)) return null;
  return daysFromCivil(y, m, d);
}

export function isoFromDays(z) {
  const { y, m, d } = civilFromDays(z);
  return `${pad(y, 4)}-${pad(m)}-${pad(d)}`;
}

/** Normalise anything date-like to 'YYYY-MM-DD'. */
export function toIso(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return isoFromDays(value);
  const text = String(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
  const z = days(text);
  return z === null ? null : isoFromDays(z);
}

export function year(iso) {
  const z = days(iso);
  return z === null ? null : civilFromDays(z).y;
}

export function month(iso) {
  const z = days(iso);
  return z === null ? null : civilFromDays(z).m;
}

export function day(iso) {
  const z = days(iso);
  return z === null ? null : civilFromDays(z).d;
}

export function addDays(iso, n) {
  const z = days(iso);
  return z === null ? null : isoFromDays(z + n);
}

/** Add months, clamping the day of month (2020-01-31 + 1m -> 2020-02-29). */
export function addMonths(iso, months) {
  const z = days(iso);
  if (z === null) return null;
  const { y, m, d } = civilFromDays(z);
  const total = y * 12 + (m - 1) + months;
  const ny = Math.floor(total / 12);
  const nm = total - ny * 12 + 1;
  return isoFromDays(daysFromCivil(ny, nm, Math.min(d, lastDayOfMonth(ny, nm))));
}

export function addYears(iso, years) {
  return addMonths(iso, years * 12);
}

/** Whole months between two dates (Python relativedelta-style, floor at 0). */
export function monthsBetween(startIso, endIso) {
  const a = days(startIso);
  const b = days(endIso);
  if (a === null || b === null) return null;
  const s = civilFromDays(a);
  const e = civilFromDays(b);
  let months = (e.y - s.y) * 12 + (e.m - s.m);
  if (e.d < s.d) months -= 1;
  return months;
}

export function daysBetween(startIso, endIso) {
  const a = days(startIso);
  const b = days(endIso);
  if (a === null || b === null) return null;
  return b - a;
}

/** Inclusive window test on ISO strings (lexicographic == chronological). */
export function within(iso, startIso, endIso) {
  const value = toIso(iso);
  if (value === null) return false;
  const lo = toIso(startIso);
  const hi = toIso(endIso);
  return (lo === null || value >= lo) && (hi === null || value <= hi);
}
