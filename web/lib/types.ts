// Mirrors src/envproof/models.py and the response models in src/envproof/server/api.py.

export type Verdict = "verified" | "failed" | "inconclusive";
export type RunStatus = "queued" | "running" | "completed" | "errored" | "superseded";
export type Severity = "error" | "warning" | "info";
export type Layer = "declared" | "static" | "runtime" | "clean_room";

export interface Evidence {
  layer: Layer;
  detail: string;
  file: string | null;
  line: number | null;
}

export interface Finding {
  code: string;
  subject: string;
  title: string;
  severity: Severity;
  confidence: "confirmed" | "likely" | "possible";
  unit: string;
  evidence: Evidence[];
  fix: { summary: string; file: string | null; snippet: string | null; status: "suggested" | "resolves" | "proven" } | null;
  suppressed: boolean;
}

export interface Check {
  id: string;
  title: string;
  status: "passed" | "failed" | "warning" | "not_verified";
  detail: string;
}

export interface Phase {
  unit: string;
  name: string;
  command: string;
  exit_code: number | null;
  duration_seconds: number;
  timed_out: boolean;
  network: boolean;
  output_tail: string;
}

export interface Report {
  verdict: Verdict;
  verdict_reason: string;
  score: number | null;
  deductions: { reason: string; points: number }[];
  checks: Check[];
  findings: Finding[];
  units: { id: string; image: string | null; image_digest: string | null; declared: number; observed: number; installed: number }[];
  phases: Phase[];
  notes: string[];
  duration_seconds: number;
}

export interface RunSummary {
  id: string;
  repository: string;
  ref: string;
  commit_sha: string | null;
  pull_request: number | null;
  trigger: string;
  status: RunStatus;
  verdict: Verdict | null;
  score: number | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunDetail extends RunSummary {
  report: Report | null;
}

export interface RepositorySummary {
  full_name: string;
  app_installed: boolean;
  latest_run: RunSummary | null;
}

export interface Identity {
  name: string;
  role: "viewer" | "admin";
}
