import Link from "next/link";

import type { RunSummary } from "@/lib/types";
import { outcome, source, when } from "@/lib/words";

export function RunsTable({ runs }: { runs: RunSummary[] }) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label="Runs">
      <table>
        <thead>
          <tr>
            <th scope="col">Repository</th>
            <th scope="col">Result</th>
            <th scope="col" className="number">
              Score
            </th>
            <th scope="col">Source</th>
            <th scope="col">Started</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => {
            const { label, tone } = outcome(run);
            return (
              <tr key={run.id}>
                <td>
                  <Link href={`/runs/${run.id}`}>{run.repository}</Link>
                </td>
                <td className={`state ${tone}`}>{label}</td>
                <td className="number">{run.score ?? "None"}</td>
                <td>{source(run)}</td>
                <td>{when(run.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
