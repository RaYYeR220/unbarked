"use client";

import { useParams } from "next/navigation";
import { RunView } from "./RunView";

export function RunFromParams() {
  const { id } = useParams<{ id: string }>();
  return <RunView key={id} id={id} />;
}
