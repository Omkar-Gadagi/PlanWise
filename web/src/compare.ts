// Compare two analyses: "I added the index. Did it help?" Pure functions (compare.test.ts).

import { fmtInt, fmtMs } from "./format";
import { indexNodes } from "./tree";
import type { Finding, PlanAnalysis } from "./types";

export interface Metric {
  label: string;
  before: string;
  after: string;
  /** after / before, or undefined when the values cannot be divided. Lower is better. */
  ratio?: number;
}

export interface Comparison {
  verdict: "better" | "worse" | "same";
  headline: string;
  metrics: Metric[];
  fixed: Finding[]; // in the baseline, gone now
  introduced: Finding[]; // new in the current plan
}

const SAME = 0.05; // timings vary a little on every run: within 5% counts as unchanged

/** The same problem on the same table, wherever the node is in the new plan. */
function keys(analysis: PlanAnalysis): Map<string, Finding> {
  const nodes = indexNodes(analysis.tree);
  const map = new Map<string, Finding>();
  for (const finding of analysis.findings) {
    const node = nodes.get(finding.node_id);
    map.set(`${finding.rule_id}|${node?.relation_name ?? node?.cte_name ?? ""}`, finding);
  }
  return map;
}

export function comparePlans(before: PlanAnalysis, after: PlanAnalysis): Comparison {
  const measured = before.summary.analyzed && after.summary.analyzed;
  const metrics: Metric[] = [];
  const add = (
    label: string,
    b: number | undefined,
    a: number | undefined,
    format: (value: number | undefined) => string,
  ) => {
    if (b === undefined || a === undefined) return;
    metrics.push({ label, before: format(b), after: format(a), ratio: b > 0 ? a / b : undefined });
  };

  const time = (p: PlanAnalysis) => p.summary.execution_time_ms ?? p.tree.actual_total_time_ms;
  if (measured) {
    add("Execution time", time(before), time(after), fmtMs);
    const blocks = ({ tree }: PlanAnalysis) =>
      tree.shared_hit_blocks === undefined
        ? undefined
        : tree.shared_hit_blocks + (tree.shared_read_blocks ?? 0);
    add("Blocks read", blocks(before), blocks(after), fmtInt);
    if (before.tree.temp_written_blocks || after.tree.temp_written_blocks) {
      add("Temp blocks written", before.tree.temp_written_blocks, after.tree.temp_written_blocks, fmtInt);
    }
  }
  add("Planner cost", before.summary.total_cost, after.summary.total_cost, fmtInt);

  const old = keys(before);
  const now = keys(after);
  // Time is what people feel; the planner's cost is only a guess, used when nothing was run.
  const ratio = metrics[0]?.ratio;
  const verdict =
    ratio === undefined || Math.abs(ratio - 1) <= SAME ? "same" : ratio < 1 ? "better" : "worse";
  return {
    verdict,
    headline: headline(verdict, ratio, measured),
    metrics,
    fixed: [...old].filter(([key]) => !now.has(key)).map(([, finding]) => finding),
    introduced: [...now].filter(([key]) => !old.has(key)).map(([, finding]) => finding),
  };
}

function headline(verdict: Comparison["verdict"], ratio: number | undefined, measured: boolean): string {
  if (verdict === "same" || ratio === undefined) return measured ? "About the same speed" : "About the same cost";
  const factor = ratio < 1 ? 1 / Math.max(ratio, 1e-6) : ratio;
  const times = factor >= 10 ? fmtInt(factor) : factor.toFixed(1);
  if (measured) return `${times}× ${ratio < 1 ? "faster" : "slower"}`;
  return `${times}× ${ratio < 1 ? "cheaper" : "more expensive"} (estimated, not run)`;
}
