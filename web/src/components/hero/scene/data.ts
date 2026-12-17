import raw from "@/data/hero.json";

export type Stratum = { key: string; label: string; tokens: number; first: number; last: number };
export type Fork = { families: string[]; routes: number; lo: number; hi: number };
export type RefutePlace = { file: number; path: string; role: string };

export type HeroData = {
  repo: string;
  repoUrl: string;
  commit: string;
  advisory: string;
  advisoryUrl: string;
  totalTokens: number;
  fileCount: number;
  routeCount: number;
  familyCount: number;
  guardedRouteCount: number;
  files: [string, number][];
  strata: Stratum[];
  guardSites: [number, number][];
  guardFiles: number[];
  forks: Fork[];
  findingFork: number;
  finding: {
    route: string;
    siblings: number;
    affectedRoutes: string[];
    file: number;
    path: string;
    line: number;
    lines: [number, string][];
    routerFile: number;
  };
  refute: RefutePlace[];
};

export const hero = raw as HeroData;

export const fmt = (n: number) => n.toLocaleString("en-US");

/** Two-digit fork label, 1-based ("07"). */
export const forkLabel = (i: number) => String(i + 1).padStart(2, "0");
