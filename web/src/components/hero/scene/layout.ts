import { hero } from "./data";

/** Volume size in world units: x = width, y = height (strata stack), z = depth. */
export const VOL = { w: 2.3, h: 2.5, d: 1.5 };

const STRATUM_GAP = 0.07;

/** Per-stratum tint, linear-ish RGB. Cool greys with a quiet bias each; the client UI sits darkest. */
const TINT: Record<string, [number, number, number]> = {
  core: [0.84, 0.86, 0.9],
  models: [0.5, 0.68, 1.0],
  retrieval: [0.44, 0.8, 0.76],
  routers: [0.92, 0.95, 1.0],
  socket: [0.74, 0.62, 0.98],
  tools: [0.56, 0.7, 0.92],
  utils: [0.62, 0.76, 1.0],
  src: [0.34, 0.37, 0.44],
  repo: [0.6, 0.62, 0.66],
};

export type Box = { x0: number; x1: number; y0: number; y1: number; z0: number; z1: number };

export type VolumeLayout = {
  cells: Box[]; // one per file, pack order
  strata: { y0: number; y1: number; label: string }[];
  /** x-extent of every fork's route batch (the router files it audits). */
  forkSpan: { x0: number; x1: number }[];
};

export type PointBuffers = {
  count: number;
  position: Float32Array;
  color: Float32Array;
  order: Float32Array;
  rand: Float32Array;
  guard: Float32Array;
  file: Float32Array;
};

/** Small deterministic PRNG so every load draws the same volume. */
function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function buildLayout(): VolumeLayout {
  const { w, h, d } = VOL;
  const total = hero.totalTokens;
  const usableH = h - STRATUM_GAP * (hero.strata.length - 1);
  const cells: Box[] = new Array(hero.files.length);
  const strata: VolumeLayout["strata"] = [];

  let yTop = h / 2;
  for (const s of hero.strata) {
    const sh = (s.tokens / total) * usableH;
    const y1 = yTop;
    const y0 = yTop - sh;
    strata.push({ y0, y1, label: s.label });
    const idx: number[] = [];
    for (let i = s.first; i <= s.last; i++) idx.push(i);
    const tok = (i: number) => hero.files[i][1];
    const sTok = idx.reduce((a, i) => a + tok(i), 0);

    if (s.key === "routers") {
      // one slab per router file, in order along x: a fork's batch is a contiguous run of slabs
      let x = -w / 2;
      for (const i of idx) {
        const sw = (tok(i) / sTok) * w;
        cells[i] = { x0: x, x1: x + sw, y0, y1, z0: -d / 2, z1: d / 2 };
        x += sw;
      }
    } else {
      // strip treemap: rows along z, cells along x, both in pack order
      const n = idx.length;
      const side = Math.sqrt((w * d) / n);
      const rows = Math.max(1, Math.min(n, Math.round(d / side)));
      const target = sTok / rows;
      const groups: number[][] = [[]];
      let acc = 0;
      for (const i of idx) {
        const g = groups[groups.length - 1];
        if (g.length && acc + tok(i) / 2 > target * groups.length && groups.length < rows) {
          groups.push([i]);
        } else {
          g.push(i);
        }
        acc += tok(i);
      }
      let z = -d / 2;
      for (const g of groups) {
        const gTok = g.reduce((a, i) => a + tok(i), 0);
        const gd = (gTok / sTok) * d;
        let x = -w / 2;
        for (const i of g) {
          const cw = (tok(i) / gTok) * w;
          cells[i] = { x0: x, x1: x + cw, y0, y1, z0: z, z1: z + gd };
          x += cw;
        }
        z += gd;
      }
    }
    yTop = y0 - STRATUM_GAP;
  }

  const forkSpan = hero.forks.map((f) => ({ x0: cells[f.lo].x0, x1: cells[f.hi].x1 }));
  return { cells, strata, forkSpan };
}

export const centroid = (b: Box): [number, number, number] => [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2, (b.z0 + b.z1) / 2];

/**
 * One point per `tokensPerPoint` tokens, file by file in pack order. Points sit on a regular lattice
 * so the volume reads as a crisp solid rather than noise: inside a file's cell they fill lattice
 * sites in reading order (top to bottom), the outer shell of the volume is lit like a solid with a
 * key light, and the interior glows dimly through it.
 */
export function buildPoints(
  layout: VolumeLayout,
  tokensPerPoint: number,
  keep?: (fileIdx: number, feature: number, r: number) => boolean,
): PointBuffers {
  const rnd = mulberry32(0x5eed);
  const total = hero.totalTokens;
  const { w, h, d } = VOL;
  const nPts = total / tokensPerPoint;
  // lattice step: ~1.7 sites per point across the filled volume
  const g = Math.cbrt((w * h * d * 0.86) / (nPts * 1.7));

  const sitesByFile = new Map<number, number[]>();
  for (const [f, frac] of hero.guardSites) {
    const list = sitesByFile.get(f) ?? [];
    list.push(frac);
    sitesByFile.set(f, list);
  }
  const guardFiles = new Set(hero.guardFiles);
  const stratumOf = new Array<string>(hero.files.length);
  const stratumTop = new Array<number>(hero.files.length);
  hero.strata.forEach((s, k) => {
    for (let i = s.first; i <= s.last; i++) {
      stratumOf[i] = s.key;
      stratumTop[i] = layout.strata[k].y1;
    }
  });

  // how much each outer face is lit, seen from the front-left camera: top, left, front lit; the far faces near black
  const FACE = { top: 0.86, left: 1.4, front: 1.15, right: 0.1, back: 0.08, bottom: 0.06 };

  const pos: number[] = [];
  const col: number[] = [];
  const ord: number[] = [];
  const rnds: number[] = [];
  const grd: number[] = [];
  const fil: number[] = [];

  let tokBefore = 0;
  hero.files.forEach(([, tokens], fi) => {
    const c = layout.cells[fi];
    const n = Math.max(1, Math.round(tokens / tokensPerPoint));
    const tint = TINT[stratumOf[fi]] ?? TINT.repo;
    const fileGain = 0.7 + rnd() * 0.45;
    const pad = g * 0.55;
    const ix0 = Math.ceil((c.x0 + pad) / g), ix1 = Math.floor((c.x1 - pad) / g);
    const iy0 = Math.ceil((c.y0 + pad * 0.6) / g), iy1 = Math.floor((c.y1 - pad * 0.6) / g);
    const iz0 = Math.ceil((c.z0 + pad) / g), iz1 = Math.floor((c.z1 - pad) / g);
    // lattice sites in reading order: top row first, then front to back, left to right
    const sites: [number, number, number][] = [];
    for (let iy = iy1; iy >= iy0; iy--)
      for (let iz = iz1; iz >= iz0; iz--) for (let ix = ix0; ix <= ix1; ix++) sites.push([ix * g, iy * g, iz * g]);
    if (!sites.length) {
      const cx = Math.round((c.x0 + c.x1) / 2 / g) * g, cy = Math.round((c.y0 + c.y1) / 2 / g) * g, cz = Math.round((c.z0 + c.z1) / 2 / g) * g;
      sites.push([cx, cy, cz]);
    }
    // choose n sites at random, then keep them in reading order; a cell too small for its tokens
    // gets free positions inside it instead of stacking points on one site
    let chosen: number[];
    if (n >= sites.length) {
      sites.length = 0;
      for (let k = 0; k < n; k++) {
        const t = (k + rnd()) / n;
        sites.push([c.x0 + g * 0.3 + rnd() * Math.max(0.001, c.x1 - c.x0 - g * 0.6), c.y1 - g * 0.3 - t * Math.max(0.001, c.y1 - c.y0 - g * 0.6), c.z0 + g * 0.3 + rnd() * Math.max(0.001, c.z1 - c.z0 - g * 0.6)]);
      }
      chosen = Array.from({ length: n }, (_, k) => k);
    } else {
      // sites on the outer shell of the volume first (so the visible faces are whole lattices),
      // then a random share of the interior
      const shellIdx: number[] = [];
      const innerIdx: number[] = [];
      sites.forEach(([x, y, z], k) => {
        const m = Math.min(x + w / 2, w / 2 - x, h / 2 - y, y + h / 2, d / 2 - z, z + d / 2);
        (m < g * 1.6 ? shellIdx : innerIdx).push(k);
      });
      const shuffle = (a: number[]) => {
        for (let k = a.length - 1; k > 0; k--) {
          const r = Math.floor(rnd() * (k + 1));
          [a[k], a[r]] = [a[r], a[k]];
        }
        return a;
      };
      const pick = shuffle(shellIdx).concat(shuffle(innerIdx));
      chosen = pick.slice(0, n).sort((a, b) => a - b);
    }
    const siteIdx = new Set((sitesByFile.get(fi) ?? []).map((frac) => Math.min(n - 1, Math.floor(frac * n))));
    const isGuardFile = guardFiles.has(fi);

    const yTop = stratumTop[fi];
    for (let j = 0; j < n; j++) {
      const isSite = siteIdx.has(j);
      const r1 = rnd();
      const r2 = rnd();
      const r3 = rnd();
      const [sx, sy, sz] = sites[chosen[j]];
      const x = sx + (r1 - 0.5) * g * 0.22;
      const y = sy;
      const z = sz + (r2 - 0.5) * g * 0.22;
      // distance to each outer face of the whole volume: the shell carries the light, the core glows faintly
      const dl = x + w / 2, dr = w / 2 - x, dt = h / 2 - y, db = y + h / 2, df = d / 2 - z, dk = z + d / 2;
      const ds = [dl, dr, dt, db, df, dk].sort((a, b) => a - b);
      const m = ds[0];
      const face =
        m === dt ? FACE.top : m === dl ? FACE.left : m === df ? FACE.front : m === dr ? FACE.right : m === dk ? FACE.back : FACE.bottom;
      const shell = Math.exp(-m / (g * 1.6));
      // the twelve edges of the volume catch the light
      const edge = Math.exp(-ds[1] / (g * 1.1)) * shell;
      // the top of every stratum is a plate lit from above
      const plate = Math.exp(-(yTop - y) / (g * 0.8));
      const feature = Math.max(edge, plate * (0.35 + 0.65 * shell));
      if (keep && !isSite && !keep(fi, feature, r3)) continue;
      const gain =
        fileGain * (0.92 + r1 * 0.16) * (0.06 + 0.94 * shell * face) + 0.55 * edge * (0.4 + 0.6 * face) + plate * (0.1 + 0.42 * shell * face);
      pos.push(x, y, z);
      col.push(tint[0] * gain, tint[1] * gain, tint[2] * gain);
      ord.push((tokBefore + (j / n) * tokens) / total);
      rnds.push(r2);
      grd.push(isSite ? 1 : isGuardFile ? 0.4 : 0);
      fil.push(fi);
    }
    tokBefore += tokens;
  });

  return {
    count: pos.length / 3,
    position: new Float32Array(pos),
    color: new Float32Array(col),
    order: new Float32Array(ord),
    rand: new Float32Array(rnds),
    guard: new Float32Array(grd),
    file: new Float32Array(fil),
  };
}

/**
 * A fork drawn as a dotted outline of the same volume plus a sparse sample of its real points (so
 * the fork's batch and the finding light up in place). Overlapping forks stay legible where
 * overlapping point clouds turn to haze.
 */
export function buildGhostPoints(
  layout: VolumeLayout,
  main: PointBuffers,
  sample: number,
  findingFile: number,
  skipFile: (fileIdx: number) => boolean = () => false,
): PointBuffers {
  const rnd = mulberry32(0x0f0e);
  const { w, h, d } = VOL;
  const sp = 0.021;
  const pos: number[] = [];
  const col: number[] = [];
  const fil: number[] = [];
  const line = (a: [number, number, number], b: [number, number, number], gain: number) => {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    const n = Math.max(2, Math.round(len / sp));
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      pos.push(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t);
      const gg = gain * (0.85 + rnd() * 0.3);
      col.push(0.74 * gg, 0.81 * gg, 0.96 * gg);
      fil.push(-1);
    }
  };
  const X0 = -w / 2, X1 = w / 2, Z0 = -d / 2, Z1 = d / 2, Y0 = -h / 2, Y1 = h / 2;
  // lit edges (seen from the front left) brighter than the far ones
  const box = (y0: number, y1: number, near: number, far: number) => {
    line([X0, y1, Z1], [X1, y1, Z1], near);
    line([X0, y1, Z0], [X0, y1, Z1], near);
    line([X0, y1, Z0], [X1, y1, Z0], far);
    line([X1, y1, Z0], [X1, y1, Z1], far * 1.4);
    if (y0 !== y1) {
      line([X0, y0, Z1], [X1, y0, Z1], near * 0.8);
      line([X0, y0, Z0], [X0, y0, Z1], near * 0.8);
    }
  };
  box(Y0, Y1, 1, 0.45);
  line([X0, Y0, Z1], [X0, Y1, Z1], 1);
  line([X1, Y0, Z1], [X1, Y1, Z1], 0.7);
  line([X0, Y0, Z0], [X0, Y1, Z0], 0.6);
  line([X1, Y0, Z0], [X1, Y1, Z0], 0.3);

  // a sparse sample of the real points, plus every point of the finding's file
  for (let i = 0; i < main.count; i++) {
    const isFind = main.file[i] === findingFile;
    if (!isFind && rnd() > sample) continue;
    if (!isFind && skipFile(main.file[i])) continue;
    pos.push(main.position[i * 3], main.position[i * 3 + 1], main.position[i * 3 + 2]);
    const k = isFind ? 1 : 0.55;
    col.push(main.color[i * 3] * k, main.color[i * 3 + 1] * k, main.color[i * 3 + 2] * k);
    fil.push(main.file[i]);
  }

  const count = pos.length / 3;
  const rands = new Float32Array(count);
  for (let i = 0; i < count; i++) rands[i] = rnd();
  return {
    count,
    position: new Float32Array(pos),
    color: new Float32Array(col),
    order: new Float32Array(count),
    rand: rands,
    guard: new Float32Array(count),
    file: new Float32Array(fil),
  };
}

/** Every point of the files in [lo, hi]: a fork's route batch, lit in place inside the fork. */
export function subsetByFiles(main: PointBuffers, lo: number, hi: number): PointBuffers {
  const keep: number[] = [];
  for (let i = 0; i < main.count; i++) if (main.file[i] >= lo && main.file[i] <= hi) keep.push(i);
  const pick3 = (a: Float32Array) => {
    const out = new Float32Array(keep.length * 3);
    keep.forEach((i, k) => out.set(a.subarray(i * 3, i * 3 + 3), k * 3));
    return out;
  };
  const pick1 = (a: Float32Array) => Float32Array.from(keep, (i) => a[i]);
  return {
    count: keep.length,
    position: pick3(main.position),
    color: pick3(main.color).map((c) => c * 0.25),
    order: pick1(main.order),
    rand: pick1(main.rand),
    guard: new Float32Array(keep.length),
    file: pick1(main.file),
  };
}
