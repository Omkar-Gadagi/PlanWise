import { useMemo, useState } from "react";
import { filterFindings } from "../filter";
import { nodeTarget, nodeTitle } from "../format";
import type { Finding, PlanNode, Severity } from "../types";
import { CopyButton } from "./CopyButton";
import { CheckCircleIcon, ExternalIcon } from "./icons";
import { SearchBox } from "./SearchBox";
import { SEVERITIES, SEVERITY_STYLE, SeverityBadge } from "./SeverityBadge";

interface Props {
  findings: Finding[];
  nodes: Map<number, PlanNode>;
  selectedId: number;
  onShowNode: (id: number) => void;
}

const PAGE = 20; // a plan with thousands of nodes can have thousands of findings

export function FindingsList({ findings, nodes, selectedId, onShowNode }: Props) {
  const [shown, setShown] = useState(PAGE);
  const [query, setQuery] = useState("");
  const [severities, setSeverities] = useState<ReadonlySet<Severity>>(new Set());
  const filtered = useMemo(
    () => filterFindings(findings, query, severities, nodes),
    [findings, query, severities, nodes],
  );

  function toggleSeverity(severity: Severity) {
    const next = new Set(severities);
    if (!next.delete(severity)) next.add(severity);
    setSeverities(next);
    setShown(PAGE);
  }

  if (findings.length === 0) {
    return (
      <div className="glass flex items-start gap-3 p-6 text-sm">
        <CheckCircleIcon className="mt-0.5 size-5 shrink-0 text-accent" />
        <div>
          <p className="font-semibold">No problems found</p>
          <p className="mt-1 text-muted">
            None of the rules matched this plan. If it is still slow, run the query for real row counts and timings.
          </p>
        </div>
      </div>
    );
  }

  return (
    <>
      {findings.length > 1 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <SearchBox
            label="Search findings"
            placeholder="Search findings"
            value={query}
            onChange={(value) => {
              setQuery(value);
              setShown(PAGE);
            }}
          />
          <div role="group" aria-label="Filter by severity" className="flex flex-wrap gap-1.5">
            {SEVERITIES.map((s) => {
              const count = findings.filter((f) => f.severity === s).length;
              return (
                count > 0 && (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={severities.has(s)}
                    onClick={() => toggleSeverity(s)}
                    className="btn aria-pressed:border-accent aria-pressed:bg-accent/15"
                  >
                    {SEVERITY_STYLE[s].label} {count}
                  </button>
                )
              );
            })}
          </div>
          <p role="status" className={filtered.length === findings.length ? "sr-only" : "w-full text-xs text-muted"}>
            Showing {filtered.length} of {findings.length} findings
          </p>
        </div>
      )}
      {filtered.length === 0 && (
        <div className="glass p-5 text-sm">
          <p className="text-muted">No finding matches.</p>
          <button
            type="button"
            onClick={() => {
              setQuery("");
              setSeverities(new Set());
            }}
            className="btn mt-3"
          >
            Show all findings
          </button>
        </div>
      )}
      {/* Next to the plan (large screens) the list scrolls by itself, so both stay in view. */}
      <div className="scroll -m-1 p-1 lg:max-h-[calc(100dvh-9rem)]">
      <ol className="space-y-3" aria-label="Findings">
        {filtered.slice(0, shown).map((f, i) => {
          const node = nodes.get(f.node_id);
          const style = SEVERITY_STYLE[f.severity];
          return (
            <li
              key={`${f.rule_id}-${f.node_id}-${i}`}
              className={`glass relative overflow-hidden p-5 pl-6 ${f.node_id === selectedId ? "ring-2 ring-accent/50" : ""}`}
            >
              <span aria-hidden="true" className={`absolute inset-y-0 left-0 w-1 ${style.bar}`} />
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge severity={f.severity} />
                <h3 className="text-sm font-semibold">{f.title}</h3>
              </div>
              <p className="mt-2.5 text-sm leading-relaxed text-muted">{f.message}</p>
              <p className="mt-2.5 text-sm leading-relaxed">
                <span className="font-semibold">Fix: </span>
                {f.suggestion}
              </p>
              {f.sql_suggestion && (
                <div className="mt-3 flex flex-wrap items-center justify-end gap-2 rounded-xl border border-line bg-field p-2.5 pl-3.5">
                  <code
                    tabIndex={0} // keyboard users must be able to scroll it
                    aria-label="Suggested SQL"
                    role="textbox"
                    aria-readonly="true"
                    className="scroll min-w-0 basis-full py-1 font-mono text-xs leading-5 whitespace-pre [scrollbar-gutter:auto]"
                  >
                    {f.sql_suggestion}
                  </code>
                  <CopyButton text={f.sql_suggestion} />
                </div>
              )}
              <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs">
                <button
                  type="button"
                  onClick={() => onShowNode(f.node_id)}
                  className="font-medium text-accent underline decoration-accent/40 underline-offset-4 hover:decoration-accent"
                >
                  Show node #{f.node_id}
                  {node ? `: ${nodeTitle(node)} ${nodeTarget(node)}`.trimEnd() : ""}
                </button>
                {f.docs_url && (
                  <a
                    href={f.docs_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-muted hover:text-accent"
                  >
                    PostgreSQL docs <ExternalIcon className="size-3" />
                    <span className="sr-only">(opens in a new tab)</span>
                  </a>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      {filtered.length > shown && (
        <button type="button" onClick={() => setShown((n) => n + PAGE)} className="btn mt-3 w-full py-2.5">
          Show more ({filtered.length - shown} less severe)
        </button>
      )}
      </div>
    </>
  );
}
