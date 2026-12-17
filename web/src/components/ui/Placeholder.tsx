import Link from "next/link";
import { Nav } from "@/components/sections/Nav";

export function Placeholder({ title, body }: { title: string; body: string }) {
  return (
    <>
      <Nav />
      <main className="container-x flex min-h-svh flex-col justify-center pt-[var(--nav-h)]">
        <div className="max-w-[40rem] py-24">
          <h1 className="h2">{title}</h1>
          <p className="lead mt-5">{body}</p>
          <p className="mt-10 text-[0.875rem] text-ink-3">
            Coming next.{" "}
            <Link href="/" className="link-u">
              Back to the overview
            </Link>
          </p>
        </div>
      </main>
    </>
  );
}
