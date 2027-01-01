import type { Evidence, Finding } from "@/lib/types";
import { FIX, SEVERITY } from "@/lib/words";

const COLUMNS = [
  { title: "Declared", layers: ["declared"], empty: "Nothing to compare" },
  { title: "Observed", layers: ["static", "runtime"], empty: "Not seen in the code" },
  { title: "Clean room", layers: ["clean_room"], empty: "No effect seen" },
] as const;

const MISSING = /not declared|names it|is not in|absent|not found|failed|does not contain|not set|missing/i;

function Cell({ title, items, empty }: { title: string; items: Evidence[]; empty: string }) {
  return (
    <div className={items.some((e) => MISSING.test(e.detail)) ? "gapped" : undefined}>
      <dt>{title}</dt>
      {items.length === 0 && <dd className="soft">{empty}</dd>}
      {items.map((item, index) => (
        <dd key={index}>
          {item.detail}
          {item.file && (
            <code>
              {item.file}
              {item.line ? `:${item.line}` : ""}
            </code>
          )}
        </dd>
      ))}
    </div>
  );
}

/** Each finding across the three layers ENVPROOF compares, so the disagreement is visible. */
export function Ledger({ findings }: { findings: Finding[] }) {
  return (
    <ul className="ledger">
      {findings.map((finding) => (
        <li key={`${finding.unit}:${finding.code}:${finding.subject}`}>
          <h3>
            <span className={finding.severity}>{SEVERITY[finding.severity]}:</span> {finding.title}
          </h3>
          <dl className="layers">
            {COLUMNS.map((column) => (
              <Cell
                key={column.title}
                title={column.title}
                empty={column.empty}
                items={finding.evidence.filter((e) => (column.layers as readonly string[]).includes(e.layer))}
              />
            ))}
          </dl>
          {finding.fix && (
            <div className="fix">
              <p>
                {finding.fix.summary}{" "}
                <span className={finding.fix.status === "proven" ? "state verified" : "soft"}>{FIX[finding.fix.status]}.</span>
              </p>
              {finding.fix.snippet && <pre>{finding.fix.snippet}</pre>}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
