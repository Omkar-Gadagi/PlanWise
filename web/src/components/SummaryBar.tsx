import { fmtInt, fmtMs } from "../format";
import type { PlanSummary } from "../types";
import { SEVERITIES, SeverityBadge } from "./SeverityBadge";
import { CheckCircleIcon } from "./icons";

export function SummaryBar({ summary }: { summary: PlanSummary }) {
  const total = SEVERITIES.reduce((n, s) => n + summary.finding_counts[s], 0);
  return (
    <section aria-label="Summary" className="glass flex flex-wrap items-center gap-x-10 gap-y-4 px-6 py-5">
      <div>
        <p className="text-xs text-muted">Execution time</p>
        <p className="text-3xl font-semibold tracking-tight tabular-nums">
          {summary.analyzed ? fmtMs(summary.execution_time_ms) : "Not run"}
        </p>
      </div>
      <dl className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="Planning" value={fmtMs(summary.planning_time_ms)} />
        <Stat label="Planner cost" value={fmtInt(summary.total_cost)} />
        <Stat label="Nodes" value={fmtInt(summary.node_count)} />
        <Stat
          label="Based on"
          value={summary.generic_plan ? "Generic plan ($n)" : summary.analyzed ? "A real run" : "Estimates"}
        />
      </dl>
      <div className="flex flex-wrap items-center gap-2 lg:ml-auto">
        {total === 0 ? (
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-accent">
            <CheckCircleIcon className="size-4" /> No problems found
          </span>
        ) : (
          SEVERITIES.filter((s) => summary.finding_counts[s] > 0).map((s) => (
            <SeverityBadge key={s} severity={s} count={summary.finding_counts[s]} />
          ))
        )}
      </div>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium tabular-nums">{value}</dd>
    </div>
  );
}
