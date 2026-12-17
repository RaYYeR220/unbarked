import type { Metadata } from "next";
import { Placeholder } from "@/components/ui/Placeholder";

export const metadata: Metadata = { title: "Benchmark" };

export default function BenchPage() {
  return (
    <Placeholder
      title="BAC-Bench results"
      body="Every arm on all 30 advisories: recall, paired recall against the fixed commit, the rank of the true finding and the cost of each run."
    />
  );
}
