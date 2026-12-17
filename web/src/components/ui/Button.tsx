import Link from "next/link";
import type { ReactNode } from "react";

type Props = {
  href: string;
  children: ReactNode;
  variant?: "primary" | "ghost";
  size?: "md" | "sm";
  /** A second, quieter compartment: what the action runs on. */
  aux?: ReactNode;
  className?: string;
};

export function Button({ href, children, variant = "primary", size = "md", aux, className = "" }: Props) {
  const external = /^https?:\/\//.test(href);
  const cls = `btn btn-${variant} ${size === "sm" ? "btn-sm" : ""} ${className}`;
  const inner = (
    <>
      <span className="btn-seg">{children}</span>
      {aux ? <span className="btn-seg btn-aux">{aux}</span> : null}
    </>
  );
  if (external) {
    return (
      <a href={href} className={cls} target="_blank" rel="noreferrer">
        {inner}
      </a>
    );
  }
  return (
    <Link href={href} className={cls}>
      {inner}
    </Link>
  );
}
