import { nodeTarget, nodeTitle } from "../format";
import type { Finding, PlanNode } from "../types";
import { CopyButton } from "./CopyButton";
import { CheckCircleIcon, ExternalIcon } from "./icons";
import { SEVERITY_STYLE, SeverityBadge } from "./SeverityBadge";

interface Props {
  findings: Finding[];
  nodes: Map<number, PlanNode>;
  selectedId: number;
  onShowNode: (id: number) => void;
}

export function FindingsList({ findings, nodes, selectedId, onShowNode }: Props) {
  if (findings.length === 0) {
    return (
      <div className="flex items-start gap-3 rounded-xl border border-teal-200 bg-teal-50 p-4 text-sm text-teal-900">
        <CheckCircleIcon className="mt-0.5 size-5 shrink-0" />
        <div>
          <p className="font-semibold">No problems found</p>
          <p className="mt-1 text-teal-800">
            None of the rules matched this plan. If it is still slow, try “Run the query” for real
            row counts and timings.
          </p>
        </div>
      </div>
    );
  }

  return (
    <ol className="space-y-3" aria-label="Findings">
      {findings.map((f, i) => {
        const node = nodes.get(f.node_id);
        const style = SEVERITY_STYLE[f.severity];
        const isSelected = f.node_id === selectedId;
        return (
          <li
            key={`${f.rule_id}-${f.node_id}-${i}`}
            className={`rounded-xl border border-l-4 border-slate-200 bg-white p-4 shadow-sm ${style.border} ${
              isSelected ? "ring-2 ring-teal-300" : ""
            }`}
          >
            <div className="flex flex-wrap items-center gap-2">
              <SeverityBadge severity={f.severity} />
              <h3 className="text-sm font-semibold text-slate-900">{f.title}</h3>
            </div>
            <button
              type="button"
              onClick={() => onShowNode(f.node_id)}
              className="mt-1 text-xs font-medium text-teal-700 underline decoration-teal-300 underline-offset-2 hover:text-teal-900"
            >
              Show node #{f.node_id}
              {node ? `: ${nodeTitle(node)} ${nodeTarget(node)}` : ""}
            </button>
            <p className="mt-2 text-sm text-slate-700">{f.message}</p>
            <p className="mt-2 text-sm text-slate-900">
              <span className="font-semibold">Fix: </span>
              {f.suggestion}
            </p>
            {f.sql_suggestion && (
              <div className="mt-3 flex items-start gap-2 rounded-lg bg-slate-900 p-2 pl-3">
                <code className="min-w-0 flex-1 break-words font-mono text-xs leading-6 text-teal-100">
                  {f.sql_suggestion}
                </code>
                <CopyButton text={f.sql_suggestion} />
              </div>
            )}
            <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
              <span className="font-mono">{f.rule_id}</span>
              {f.docs_url && (
                <a
                  href={f.docs_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-slate-500 hover:text-teal-700"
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
  );
}
