import type { Metadata } from "next";
import Link from "next/link";

import { Shell } from "@/components/shell";
import { api } from "@/lib/api";
import type { RepositorySummary } from "@/lib/types";
import { outcome, when } from "@/lib/words";

export const metadata: Metadata = { title: "Repositories" };

export default async function Repositories() {
  const repositories = await api<RepositorySummary[]>("/api/v1/repositories");
  return (
    <Shell current="repositories">
      <h1>Repositories</h1>
      <div className="gap">
        {repositories.length === 0 ? (
          <p>No repositories yet. They appear after their first run.</p>
        ) : (
          <div className="scroll" tabIndex={0} role="region" aria-label="Repositories">
            <table>
              <thead>
                <tr>
                  <th scope="col">Repository</th>
                  <th scope="col">Latest result</th>
                  <th scope="col">Checked</th>
                  <th scope="col">Pull requests</th>
                </tr>
              </thead>
              <tbody>
                {repositories.map(({ full_name, latest_run, app_installed }) => {
                  const state = latest_run && outcome(latest_run);
                  return (
                    <tr key={full_name}>
                      <td>
                        <Link href={`/?repository=${encodeURIComponent(full_name)}`}>{full_name}</Link>
                      </td>
                      <td>
                        {latest_run && state ? (
                          <Link href={`/runs/${latest_run.id}`} className={`state ${state.tone}`}>
                            {state.label}
                          </Link>
                        ) : (
                          "No runs"
                        )}
                      </td>
                      <td>{latest_run ? when(latest_run.created_at) : "Never"}</td>
                      <td>{app_installed ? "Checked automatically" : "GitHub App not installed"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Shell>
  );
}
