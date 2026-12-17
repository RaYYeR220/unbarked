export const num = (n: number) => n.toLocaleString("en-US");

/** 761310 -> "761K", 1327979 -> "1.33M" */
export function tokens(n: number | null | undefined): string {
  if (n === null || n === undefined) return "–";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 1 : 2)}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}K`;
  return String(n);
}

export const usd = (n: number | null | undefined) =>
  n === null || n === undefined ? "–" : n < 0.01 && n > 0 ? "<$0.01" : `$${n.toFixed(2)}`;

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined) return "–";
  if (s < 60) return `${Math.round(s)} s`;
  const m = Math.floor(s / 60);
  const r = Math.round(s % 60);
  return r ? `${m} min ${r} s` : `${m} min`;
}

export const pct = (x: number) => `${Math.round(x * 100)}%`;

/** plural(1, "guard") -> "1 guard", plural(3, "route") -> "3 routes" */
export const plural = (n: number, word: string, many = `${word}s`) => `${num(n)} ${n === 1 ? word : many}`;

export const shortSha = (sha: string) => sha.slice(0, 7);

/** "https://github.com/open-webui/open-webui" -> "open-webui/open-webui" */
export const repoName = (url: string) => url.replace(/^https:\/\/github\.com\//, "").replace(/\.git$/, "");

export function blobUrl(repo: string, commit: string, file: string, start?: number | null, end?: number | null) {
  const base = `${repo.replace(/\.git$/, "")}/blob/${commit}/${file.split("/").map(encodeURIComponent).join("/")}`;
  if (!start) return base;
  return end && end !== start ? `${base}#L${start}-L${end}` : `${base}#L${start}`;
}

export const commitUrl = (repo: string, commit: string) => `${repo.replace(/\.git$/, "")}/commit/${commit}`;

export const lines = (s?: number | null, e?: number | null) => (!s ? null : e && e !== s ? `L${s}–${e}` : `L${s}`);
