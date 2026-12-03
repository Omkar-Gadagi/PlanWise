import { fmtInt, fmtKb, fmtMs, nodeTarget, nodeTitle } from "../format";
import type { PlanNode } from "../types";

type Row = [label: string, value: string | undefined];

export function NodeDetails({ node }: { node: PlanNode }) {
  const int = (n: number | undefined) => (n === undefined ? undefined : fmtInt(n));
  const blocks = (n: number | undefined) => (n === undefined ? undefined : `${fmtInt(n)} blocks`);
  const groups: [string, Row[]][] = [
    [
      "Rows",
      [
        ["Estimated", fmtInt(node.plan_rows)],
        ["Actual (per loop)", int(node.actual_rows)],
        ["Loops", int(node.actual_loops)],
        ["Removed by filter", int(node.rows_removed_by_filter)],
        ["Removed by join filter", int(node.rows_removed_by_join_filter)],
        ["Removed by recheck", int(node.rows_removed_by_index_recheck)],
      ],
    ],
    [
      "Time and memory",
      [
        ["Self time", node.self_time_ms === undefined ? undefined : `${fmtMs(node.self_time_ms)} (${(node.self_time_pct ?? 0).toFixed(1)}%)`],
        ["Total (per loop)", node.actual_total_time_ms === undefined ? undefined : fmtMs(node.actual_total_time_ms)],
        ["Sort", node.sort_method && `${node.sort_method}, ${fmtKb(node.sort_space_used_kb)} ${(node.sort_space_type ?? "").toLowerCase()}`],
        ["Hash batches", node.hash_batches === undefined ? undefined : `${node.hash_batches} (planned ${node.original_hash_batches ?? node.hash_batches})`],
        ["Peak memory", node.peak_memory_usage_kb === undefined ? undefined : fmtKb(node.peak_memory_usage_kb)],
        ["Workers", node.workers_planned === undefined ? undefined : node.workers_launched === undefined ? `${node.workers_planned} planned` : `${node.workers_launched} of ${node.workers_planned} planned`],
      ],
    ],
    [
      "Conditions",
      [
        ["Filter", node.filter],
        ["Index", node.index_cond],
        ["Recheck", node.recheck_cond],
        ["Hash", node.hash_cond],
        ["Merge", node.merge_cond],
        ["Join filter", node.join_filter],
        ["Sort key", node.sort_key?.join(", ")],
      ],
    ],
    [
      "I/O, including children",
      [
        ["From cache", blocks(node.shared_hit_blocks)],
        ["From disk", blocks(node.shared_read_blocks)],
        ["Temp read", blocks(node.temp_read_blocks || undefined)],
        ["Temp written", blocks(node.temp_written_blocks || undefined)],
        ["Heap fetches", int(node.heap_fetches)],
        ["Heap blocks", node.exact_heap_blocks === undefined ? undefined : `${fmtInt(node.exact_heap_blocks)} exact, ${fmtInt(node.lossy_heap_blocks ?? 0)} lossy`],
      ],
    ],
    [
      "Planner",
      [
        ["Join type", node.join_type],
        ["Strategy", node.strategy],
        ["Index used", node.index_name],
        ["Cost", `${fmtInt(node.startup_cost)} to ${fmtInt(node.total_cost)}`],
        ["Row width", `${node.plan_width} bytes`],
      ],
    ],
  ];

  return (
    <section aria-label={`Details of node ${node.id}`} className="border-t border-line p-5">
      <h3 className="mb-4 text-sm font-semibold">
        <span className="font-mono font-normal text-muted">#{node.id}</span> {nodeTitle(node)}{" "}
        <span className="font-normal text-muted">{nodeTarget(node)}</span>
      </h3>
      <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
        {groups.map(([title, rows]) => {
          const present = rows.filter(([, value]) => value !== undefined && value !== "");
          if (present.length === 0) return null;
          return (
            <div key={title} className="min-w-0">
              <h4 className="mb-2 text-xs font-semibold">{title}</h4>
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs">
                {present.map(([label, value]) => (
                  <div key={label} className="contents">
                    <dt className="text-muted">{label}</dt>
                    <dd className="scroll max-h-32 font-mono break-words [scrollbar-gutter:auto]">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          );
        })}
      </div>
    </section>
  );
}
