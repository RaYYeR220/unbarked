/** One loop of the mechanism, in seconds. */
export const LOOP = 16.5;

export const T = {
  readEnd: 2.4,
  scan0: 2.55,
  scan1: 4.75,
  forkOut0: 5.0,
  forkOutDur: 1.5,
  forkStagger: 0.055,
  ghostScan0: 6.0,
  find0: 8.1,
  leader0: 8.35,
  leader1: 8.8,
  card0: 8.6,
  refute0: 10.1,
  refuteSeg: 0.6,
  stamp: 12.7,
  cardOut: 14.0,
  fold0: 14.25,
  foldDur: 1.3,
  rest: 15.6,
} as const;

export const clamp01 = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);
export const ramp = (t: number, a: number, b: number) => clamp01((t - a) / (b - a));
export const easeOutCubic = (x: number) => 1 - Math.pow(1 - x, 3);
export const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x));
export const easeInOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
/** 0 → 1 → 0 window with soft edges. */
export const window01 = (t: number, a: number, b: number, edge = 0.25) => ramp(t, a, a + edge) * (1 - ramp(t, b - edge, b));

export type Phase = "read" | "scout" | "fork" | "find" | "refute" | "fold";

export function phaseAt(t: number): Phase {
  if (t < T.readEnd) return "read";
  if (t < T.forkOut0) return "scout";
  if (t < T.find0) return "fork";
  if (t < T.refute0) return "find";
  if (t < T.fold0) return "refute";
  return "fold";
}

/** Fork k's separation, 0 (inside the main volume) → 1 (in place on the trail). */
export function forkOut(t: number, k: number, n: number) {
  const out = easeOutExpo(ramp(t, T.forkOut0 + k * T.forkStagger, T.forkOut0 + k * T.forkStagger + T.forkOutDur));
  const back = easeInOut(ramp(t, T.fold0 + (n - 1 - k) * 0.03, T.fold0 + (n - 1 - k) * 0.03 + T.foldDur));
  return out * (1 - back);
}

/** Refute trace progress in segments: 0..4 (place k reached at k+1). */
export function refuteProgress(t: number, places: number) {
  return clamp01((t - T.refute0) / (T.refuteSeg * places)) * places;
}
