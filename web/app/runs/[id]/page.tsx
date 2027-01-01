import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { CheckAgain } from "@/components/forms";
import { Ledger } from "@/components/ledger";
import { Refresh } from "@/components/refresh";
import { Shell } from "@/components/shell";
import { api, ApiError, identity } from "@/lib/api";
import type { Report, RunDetail } from "@/lib/types";
import { CHECK, isActive, outcome, seconds, source, when } from "@/lib/words";

export const metadata: Metadata = { title: "Run" };

async function load(id: string): Promise<RunDetail> {
  try {
    return await api<RunDetail>(`/api/v1/runs/${encodeURIComponent(id)}`);
  } catch (error) {
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) notFound();
    throw error;
  }
}

const WAITING = {
  queued: "Waiting for a free worker.",
  running: "Installing and testing in a clean container. This usually takes a few minutes.",
  superseded: "A newer commit arrived before this check started, so it was skipped.",
  errored: "ENVPROOF could not run this check.",
  completed: "",
} as const;

export default async function Run({ params }: { params: Promise<{ id: string }> }) {
  const [run, me] = await Promise.all([params.then(({ id }) => load(id)), identity()]);
  const { label, tone } = outcome(run);
  const report = run.report;
  return (
    <Shell>
      <div className="verdict">
        <p className={`state ${tone}`} role="status">
          {label}
          {run.score !== null && `, ${run.score} of 100`}
        </p>
        <h1>{report?.verdict_reason ?? WAITING[run.status]}</h1>
        {run.error && <p>{run.error}</p>}
        <p className="soft">
          {run.repository}, {source(run)}. Started {when(run.created_at)}
          {report && `, took ${seconds(report.duration_seconds)}`}.
        </p>
        <div className="actions">
          {me.role === "admin" && !isActive(run) && <CheckAgain id={run.id} />}
          {report && (
            <>
              <a href={`/runs/${run.id}/report?format=html`}>Download report (HTML)</a>
              <a href={`/runs/${run.id}/report?format=markdown`}>Markdown</a>
              <a href={`/runs/${run.id}/report?format=json`}>JSON</a>
            </>
          )}
        </div>
      </div>
      {report && <Details report={report} />}
      {isActive(run) && <Refresh />}
    </Shell>
  );
}

function unitName(id: string): string {
  const [language, folder] = id.split(/:(.*)/);
  const name = language === "node" ? "Node project" : "Python project";
  return folder && folder !== "." ? `${name} in ${folder}` : name;
}

function Details({ report }: { report: Report }) {
  const active = report.findings.filter((f) => !f.suppressed);
  const gaps = active.filter((f) => f.severity !== "info");
  const notes = active.filter((f) => f.severity === "info");
  const suppressed = report.findings.filter((f) => f.suppressed);
  return (
    <div className="report">
      <div>
        <section>
          <h2>What to fix</h2>
          {gaps.length > 0 ? <Ledger findings={gaps} /> : <p>No gaps found.</p>}
        </section>
        {notes.length > 0 && (
          <section className="gap">
            <h2>Worth knowing</h2>
            <Ledger findings={notes} />
          </section>
        )}
        {suppressed.length > 0 && (
          <section className="gap">
            <h2>Suppressed by the repository</h2>
            <ul>
              {suppressed.map((f) => (
                <li key={f.unit + f.code + f.subject}>{f.title}</li>
              ))}
            </ul>
          </section>
        )}
        {report.phases.length > 0 && (
          <section className="gap">
            <h2>Commands that ran</h2>
            {report.phases.map((phase, index) => (
              <details key={index}>
                <summary>
                  <code>{phase.command}</code>{" "}
                  <span className={phase.exit_code === 0 ? "soft" : "failed"}>
                    {phase.timed_out ? "stopped at its time limit" : phase.exit_code === 0 ? "succeeded" : `exit code ${phase.exit_code}`}
                    {`, ${seconds(phase.duration_seconds)}, network ${phase.network ? "on" : "off"}`}
                  </span>
                </summary>
                <pre tabIndex={0}>{phase.output_tail || "No output"}</pre>
              </details>
            ))}
          </section>
        )}
      </div>
      <aside>
        <h2>Checks</h2>
        <ul className="checks">
          {report.checks.map((check) => (
            <li key={check.id}>
              <div className="line">
                <span>{check.title}</span>
                <span className={`state ${check.status}`}>{CHECK[check.status]}</span>
              </div>
              <p className="soft">{check.detail}</p>
            </li>
          ))}
        </ul>
        {report.deductions.length > 0 && (
          <section className="gap">
            <h2>Score</h2>
            <ul className="checks">
              {report.deductions.map((item, index) => (
                <li key={index} className="line">
                  <span>{item.reason}</span>
                  <span>-{item.points}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {report.units.map((unit) => (
          <section className="gap" key={unit.id}>
            <h2>{unitName(unit.id)}</h2>
            <p>
              {unit.declared} declared, {unit.observed} observed, {unit.installed} installed
            </p>
            <p className="soft">
              <code>{unit.image_digest ?? unit.image}</code>
            </p>
          </section>
        ))}
        {report.notes.length > 0 && (
          <section className="gap">
            <h2>Notes</h2>
            <ul>
              {report.notes.map((note, index) => (
                <li key={index}>{note}</li>
              ))}
            </ul>
          </section>
        )}
      </aside>
    </div>
  );
}
