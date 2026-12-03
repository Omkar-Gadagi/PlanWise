import type { ReactNode } from "react";
import type { Comparison } from "../compare";
import type { Finding } from "../types";
import { CheckCircleIcon, WarningIcon } from "./icons";

interface Props {
  comparison: Comparison;
  baselineLabel: string;
  onClear: () => void;
}

const VERDICT = { better: "text-accent", worse: "text-critical", same: "text-fg" };

export function ComparisonCard({ comparison: c, baselineLabel, onClear }: Props) {
  return (
    <section aria-label="Comparison with the baseline" className="glass px-6 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-xs text-muted">Compared with: {baselineLabel}</p>
          <p className={`text-2xl font-semibold tracking-tight ${VERDICT[c.verdict]}`}>{c.headline}</p>
        </div>
        <button type="button" onClick={onClear} className="btn">
          Stop comparing
        </button>
      </div>
      <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {c.metrics.map((m) => (
          <div key={m.label} className="rounded-xl border border-line bg-raised px-4 py-3">
            <dt className="text-xs text-muted">{m.label}</dt>
            <dd className="mt-1 text-sm tabular-nums">
              <span className="text-muted">
                <span className="sr-only">before </span>
                {m.before}
              </span>
              <span aria-hidden="true" className="mx-1.5 text-muted">
                →
              </span>
              <span className="font-semibold">
                <span className="sr-only">now </span>
                {m.after}
              </span>
            </dd>
          </div>
        ))}
      </dl>
      {c.fixed.length + c.introduced.length > 0 && (
        <div className="mt-4 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
          <FindingNames title="Fixed" findings={c.fixed} icon={<CheckCircleIcon className="size-4 text-accent" />} />
          <FindingNames title="New" findings={c.introduced} icon={<WarningIcon className="size-4 text-warning" />} />
        </div>
      )}
    </section>
  );
}

function FindingNames({ title, findings, icon }: { title: string; findings: Finding[]; icon: ReactNode }) {
  if (findings.length === 0) return null;
  return (
    <div>
      <h3 className="mb-1.5 font-medium">{title}</h3>
      <ul className="space-y-1 text-muted">
        {findings.map((f) => (
          <li key={`${f.rule_id}-${f.node_id}`} className="flex items-start gap-2">
            <span className="mt-0.5 shrink-0">{icon}</span>
            {f.title}
          </li>
        ))}
      </ul>
    </div>
  );
}
