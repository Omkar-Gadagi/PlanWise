// Small, pure formatting helpers (unit-tested in format.test.ts).

import type { PlanNode } from "./types";

const intFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function fmtInt(value: number | undefined): string {
  return value === undefined ? "–" : intFormat.format(value);
}

export function fmtMs(ms: number | undefined): string {
  if (ms === undefined) return "–";
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  if (ms >= 1) return `${ms.toFixed(1)} ms`;
  return `${ms.toFixed(3)} ms`;
}

export function fmtKb(kb: number | undefined): string {
  if (kb === undefined) return "–";
  return kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${intFormat.format(kb)} kB`;
}

/** "Parallel Seq Scan", since JSON says node_type "Seq Scan" + parallel_aware: true. */
export function nodeTitle(node: PlanNode): string {
  return node.parallel_aware ? `Parallel ${node.node_type}` : node.node_type;
}

/** "on orders" / "using products_sku_key" / "" */
export function nodeTarget(node: PlanNode): string {
  if (node.relation_name) {
    const alias =
      node.alias && node.alias !== node.relation_name ? ` ${node.alias}` : "";
    return `on ${node.relation_name}${alias}`;
  }
  if (node.cte_name) return `on ${node.cte_name}`;
  if (node.index_name) return `using ${node.index_name}`;
  if (node.subplan_name) return node.subplan_name;
  return "";
}

/** How far off the row estimate is: 15000 means "15,000x more than planned". */
export function estimateFactor(node: PlanNode): number | undefined {
  if (node.actual_rows === undefined || !node.actual_loops) return undefined;
  const actual = Math.max(node.actual_rows, 1);
  const planned = Math.max(node.plan_rows, 1);
  return actual >= planned ? actual / planned : -(planned / actual);
}
