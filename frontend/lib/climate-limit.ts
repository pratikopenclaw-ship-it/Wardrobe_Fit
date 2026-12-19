// FORK
// The same rounding as climate_limit in backend/app/services/wash_rules.py. Worked out in
// hundredths, because 2.5 * 0.6 and friends are not exact in floating point.
export function climateLimit(limit: number, multiplier: number): number {
  if (limit <= 0) return 0;
  return Math.max(1, Math.floor((limit * Math.round(multiplier * 100) + 50) / 100));
}
