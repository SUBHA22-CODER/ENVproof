import type { RunSummary } from "./types";

const VERDICT = { verified: "Verified", failed: "Failed", inconclusive: "Inconclusive" } as const;
const STATUS = {
  queued: "Waiting",
  running: "Checking",
  completed: "Finished",
  errored: "Could not run",
  superseded: "Replaced by a newer commit",
} as const;

export const CHECK = { passed: "Passed", failed: "Failed", warning: "Warning", not_verified: "Not verified" } as const;
export const SEVERITY = { error: "Error", warning: "Warning", info: "Note" } as const;
export const FIX = {
  suggested: "Suggested, not tested",
  resolves: "Tested: it provides the module",
  proven: "Proven: the tests pass with it",
} as const;

export const isActive = (run: RunSummary) => run.status === "queued" || run.status === "running";

export function outcome(run: RunSummary): { label: string; tone: string } {
  if (run.verdict) return { label: VERDICT[run.verdict], tone: run.verdict };
  return { label: STATUS[run.status], tone: isActive(run) ? "active" : "inconclusive" };
}

export function when(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(iso)) + " UTC";
}

export function source(run: RunSummary): string {
  const commit = run.commit_sha ? ` at ${run.commit_sha.slice(0, 7)}` : "";
  return (run.pull_request ? `Pull request ${run.pull_request}` : run.ref === "HEAD" ? "Default branch" : run.ref) + commit;
}

export function seconds(value: number): string {
  return value < 90 ? `${Math.round(value)} s` : `${Math.floor(value / 60)} min ${Math.round(value % 60)} s`;
}
