import { fmtInt, fmtMs } from "../format";
import type { PlanSummary } from "../types";
import { SEVERITIES, SeverityBadge } from "./SeverityBadge";
import { CheckCircleIcon } from "./icons";

export function SummaryBar({ summary }: { summary: PlanSummary }) {
  const total = SEVERITIES.reduce((n, s) => n + summary.finding_counts[s], 0);
  return (
    <section
      aria-label="Summary"
      className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm"
    >
      <dl className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <Stat
          label="Execution time"
          value={summary.analyzed ? fmtMs(summary.execution_time_ms) : "not run"}
          strong
        />
        <Stat label="Planning time" value={fmtMs(summary.planning_time_ms)} />
        <Stat label="Nodes" value={fmtInt(summary.node_count)} />
        <Stat label="Total cost" value={fmtInt(summary.total_cost)} />
        <Stat
          label="Mode"
          value={summary.generic_plan ? "Generic plan ($n)" : summary.analyzed ? "Analyzed" : "Estimates only"}
        />
      </dl>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        {total === 0 ? (
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-teal-700">
            <CheckCircleIcon className="size-4" /> No problems found
          </span>
        ) : (
          SEVERITIES.map((s) => <SeverityBadge key={s} severity={s} count={summary.finding_counts[s]} />)
        )}
      </div>
    </section>
  );
}

function Stat({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className={strong ? "text-base font-semibold tabular-nums" : "font-medium tabular-nums"}>{value}</dd>
    </div>
  );
}
