import type { Metadata } from "next";
import Link from "next/link";

import { CheckForm } from "@/components/forms";
import { Refresh } from "@/components/refresh";
import { RunsTable } from "@/components/runs-table";
import { Shell } from "@/components/shell";
import { api, identity } from "@/lib/api";
import type { RunSummary, Verdict } from "@/lib/types";
import { isActive } from "@/lib/words";

export const metadata: Metadata = { title: "Runs" };

const VERDICTS: Verdict[] = ["verified", "failed", "inconclusive"];

interface Query {
  cursor?: string;
  verdict?: string;
  repository?: string;
}

export default async function Runs({ searchParams }: { searchParams: Promise<Query> }) {
  const query = await searchParams;
  const verdict = VERDICTS.find((v) => v === query.verdict);
  const filters = new URLSearchParams();
  if (verdict) filters.set("verdict", verdict);
  if (query.repository) filters.set("repository", query.repository);
  const request = new URLSearchParams(filters);
  if (query.cursor) request.set("cursor", query.cursor);
  const [me, page] = await Promise.all([
    identity(),
    api<{ items: RunSummary[]; next_cursor: string | null }>(`/api/v1/runs?${request}`),
  ]);
  const filtered = filters.size > 0;
  const older = new URLSearchParams(filters);
  if (page.next_cursor) older.set("cursor", page.next_cursor);

  return (
    <Shell current="runs">
      <h1>Runs</h1>
      {me.role === "admin" && (
        <section className="stack start" aria-label="Check a repository">
          <CheckForm />
        </section>
      )}
      <form className="fields gap" role="search" aria-label="Find runs">
        <label>
          Repository
          <input name="repository" defaultValue={query.repository} placeholder="owner/name" />
        </label>
        <label className="short">
          Result
          <select name="verdict" defaultValue={verdict ?? ""}>
            <option value="">Any</option>
            <option value="verified">Verified</option>
            <option value="failed">Failed</option>
            <option value="inconclusive">Inconclusive</option>
          </select>
        </label>
        <button className="quiet">Filter</button>
      </form>
      <div className="gap">
        {page.items.length > 0 ? (
          <RunsTable runs={page.items} />
        ) : filtered ? (
          <p>
            No runs match. <Link href="/">Show all runs</Link>
          </p>
        ) : (
          <p>No runs yet. Open a pull request in a connected repository, or check one above.</p>
        )}
        {page.next_cursor && (
          <p className="actions">
            <Link href={`/?${older}`}>Older runs</Link>
          </p>
        )}
      </div>
      {page.items.some(isActive) && <Refresh />}
    </Shell>
  );
}
