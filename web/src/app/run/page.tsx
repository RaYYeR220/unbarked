import type { Metadata } from "next";
import { Suspense } from "react";
import { Nav } from "@/components/sections/Nav";
import { RunPicker } from "@/components/run/RunPicker";
import { loadIndex, MAIN_ARM } from "@/lib/bench-data";
import a from "@/components/app/app.module.css";

export const metadata: Metadata = { title: "Run it live" };

export default function RunPage() {
  const index = loadIndex();
  const stored = Object.entries(index.runs)
    .filter(([, arms]) => arms[MAIN_ARM]?.includes("vuln"))
    .map(([id]) => id);
  return (
    <>
      <Nav />
      <main className={`container-x ${a.page}`}>
        <h1 className={a.title}>Run it live</h1>
        <p className={a.lede}>
          Play back Unbarked on one of the 30 BAC-Bench advisories, start it live on the vulnerable commit, or audit a
          public repository of your own.
        </p>
        <Suspense fallback={null}>
          <RunPicker stored={stored} />
        </Suspense>
      </main>
    </>
  );
}
