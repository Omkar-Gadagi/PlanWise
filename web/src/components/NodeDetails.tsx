import { fmtInt, fmtKb, fmtMs, nodeTarget, nodeTitle } from "../format";
import type { PlanNode } from "../types";

type Row = [label: string, value: string | undefined];

export function NodeDetails({ node }: { node: PlanNode }) {
  const blocks = (n: number | undefined) => (n === undefined ? undefined : `${fmtInt(n)} blocks`);
  const groups: [string, Row[]][] = [
    [
      "Node",
      [
        ["Relationship", node.parent_relationship],
        ["Join type", node.join_type],
        ["Strategy", node.strategy],
        ["Index", node.index_name],
        ["Cost", `${node.startup_cost} … ${node.total_cost}`],
        ["Width", `${node.plan_width} bytes`],
      ],
    ],
    [
      "Rows",
      [
        ["Estimated", fmtInt(node.plan_rows)],
        ["Actual (per loop)", node.actual_rows === undefined ? undefined : fmtInt(node.actual_rows)],
        ["Loops", node.actual_loops === undefined ? undefined : fmtInt(node.actual_loops)],
        ["Removed by filter", optInt(node.rows_removed_by_filter)],
        ["Removed by join filter", optInt(node.rows_removed_by_join_filter)],
        ["Removed by recheck", optInt(node.rows_removed_by_index_recheck)],
      ],
    ],
    [
      "Conditions",
      [
        ["Filter", node.filter],
        ["Index cond", node.index_cond],
        ["Recheck cond", node.recheck_cond],
        ["Hash cond", node.hash_cond],
        ["Merge cond", node.merge_cond],
        ["Join filter", node.join_filter],
        ["Sort key", node.sort_key?.join(", ")],
      ],
    ],
    [
      "Time & memory",
      [
        ["Total time (per loop)", node.actual_total_time_ms === undefined ? undefined : fmtMs(node.actual_total_time_ms)],
        ["Self time", node.self_time_ms === undefined ? undefined : `${fmtMs(node.self_time_ms)} (${node.self_time_pct?.toFixed(1)}%)`],
        ["Sort", node.sort_method && `${node.sort_method}, ${fmtKb(node.sort_space_used_kb)} (${node.sort_space_type})`],
        ["Hash batches", node.hash_batches === undefined ? undefined : `${node.hash_batches} (planned ${node.original_hash_batches ?? "?"})`],
        ["Peak memory", node.peak_memory_usage_kb === undefined ? undefined : fmtKb(node.peak_memory_usage_kb)],
        ["Workers", node.workers_planned === undefined ? undefined : `${node.workers_launched ?? "?"} launched of ${node.workers_planned} planned`],
      ],
    ],
    [
      "I/O (cumulative, includes children)",
      [
        ["Shared hit", blocks(node.shared_hit_blocks)],
        ["Shared read", blocks(node.shared_read_blocks)],
        ["Temp read", blocks(node.temp_read_blocks)],
        ["Temp written", blocks(node.temp_written_blocks)],
        ["Heap fetches", optInt(node.heap_fetches)],
        ["Heap blocks", node.exact_heap_blocks === undefined ? undefined : `exact ${fmtInt(node.exact_heap_blocks)}, lossy ${fmtInt(node.lossy_heap_blocks ?? 0)}`],
      ],
    ],
  ];

  return (
    <section aria-label={`Details of node ${node.id}`} className="border-t border-slate-200 p-4">
      <h3 className="mb-3 text-sm font-semibold">
        <span className="font-mono text-slate-400">#{node.id}</span> {nodeTitle(node)}{" "}
        <span className="font-normal text-slate-600">{nodeTarget(node)}</span>
      </h3>
      <div className="grid gap-4 sm:grid-cols-2">
        {groups.map(([title, rows]) => {
          const present = rows.filter(([, value]) => value !== undefined && value !== "");
          if (present.length === 0) return null;
          return (
            <div key={title}>
              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</h4>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
                {present.map(([label, value]) => (
                  <div key={label} className="contents">
                    <dt className="text-slate-500">{label}</dt>
                    <dd className="break-words font-mono text-slate-800">{value}</dd>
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

function optInt(n: number | undefined): string | undefined {
  return n === undefined ? undefined : fmtInt(n);
}
