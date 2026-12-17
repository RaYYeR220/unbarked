import type { Metadata } from "next";
import { Placeholder } from "@/components/ui/Placeholder";

export const metadata: Metadata = { title: "Benchmark case" };

export default function BenchCasePage() {
  return (
    <Placeholder
      title="Benchmark case"
      body="One advisory in full: the routes it affects, what each arm reported on the vulnerable and the fixed commit, and the judge's reasoning."
    />
  );
}
