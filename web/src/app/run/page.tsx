import type { Metadata } from "next";
import { Placeholder } from "@/components/ui/Placeholder";

export const metadata: Metadata = { title: "Run it live" };

export default function RunPage() {
  return (
    <Placeholder
      title="Run it live"
      body="Start an audit on open-webui at the vulnerable commit, or on any public repository, and watch the scout, the forks and the refutes as they happen."
    />
  );
}
