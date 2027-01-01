import Link from "next/link";
import type { ReactNode } from "react";

import { signOut } from "@/lib/actions";
import { identity } from "@/lib/api";

export async function Shell({ current, children }: { current?: "runs" | "repositories"; children: ReactNode }) {
  const me = await identity();
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="bar">
        <Link className="name" href="/">
          ENVPROOF
        </Link>
        <nav aria-label="Main">
          <Link href="/" aria-current={current === "runs" ? "page" : undefined}>
            Runs
          </Link>
          <Link href="/repositories" aria-current={current === "repositories" ? "page" : undefined}>
            Repositories
          </Link>
        </nav>
        <form action={signOut}>
          <span>
            {me.name} ({me.role})
          </span>
          <button className="plain">Sign out</button>
        </form>
      </header>
      <main id="main" className="page">
        {children}
      </main>
    </>
  );
}
