"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Wordmark } from "@/components/ui/Wordmark";
import { Button } from "@/components/ui/Button";
import { site } from "@/lib/site";

export function Nav() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  return (
    <header
      className="fixed inset-x-0 top-0 z-50 transition-[background-color,box-shadow,backdrop-filter] duration-300"
      style={{
        height: "var(--nav-h)",
        background: scrolled ? "rgb(10 11 13 / 0.72)" : "transparent",
        backdropFilter: scrolled ? "blur(14px) saturate(1.2)" : "none",
        WebkitBackdropFilter: scrolled ? "blur(14px) saturate(1.2)" : "none",
        boxShadow: scrolled ? "inset 0 -1px 0 var(--line)" : "none",
      }}
    >
      <nav className="container-x flex h-full items-center justify-between" aria-label="Main">
        <Link href="/" aria-label="Unbarked home" className="rounded-[2px]">
          <Wordmark />
        </Link>
        <div className="flex items-center gap-1 sm:gap-2">
          <Link href="/#how" className="link hidden px-3 py-2 text-[0.875rem] md:inline-block">
            How it works
          </Link>
          <Link href="/bench" className="link hidden px-3 py-2 text-[0.875rem] md:inline-block">
            Benchmark
          </Link>
          <a href={site.docs} target="_blank" rel="noreferrer" className="link hidden px-3 py-2 text-[0.875rem] sm:inline-block">
            Docs
          </a>
          <Button href={site.github} variant="ghost" size="sm" className="ml-2">
            GitHub
          </Button>
        </div>
      </nav>
    </header>
  );
}
