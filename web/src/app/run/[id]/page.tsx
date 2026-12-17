import type { Metadata } from "next";
import { Suspense } from "react";
import { Nav } from "@/components/sections/Nav";
import { RunFromParams } from "@/components/run/RunFromParams";

export const metadata: Metadata = { title: "Run", robots: { index: false } };

export default function RunIdPage() {
  return (
    <>
      <Nav />
      <main>
        <Suspense fallback={null}>
          <RunFromParams />
        </Suspense>
      </main>
    </>
  );
}
