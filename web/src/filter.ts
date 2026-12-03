// Searching and filtering the plan and the findings. Pure functions (filter.test.ts).

import { estimateFactor, nodeTarget, nodeTitle } from "./format";
import { ancestorIds } from "./tree";
import type { Finding, PlanNode, Severity } from "./types";

export type NodeFilter = "all" | "findings" | "slow" | "estimates";

export const SLOW_PCT = 10;
export const ESTIMATE_OFF = 10;

/** Every word must appear somewhere, in any order: "seq orders" finds "Seq Scan on orders". */
function matches(query: string, haystack: string): boolean {
  const text = haystack.toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word));
}

function nodeText(node: PlanNode): string {
  return [
    `#${node.id}`,
    nodeTitle(node),
    nodeTarget(node),
    node.index_name,
    node.join_type,
    node.filter,
    node.index_cond,
    node.hash_cond,
    node.merge_cond,
    node.join_filter,
    node.sort_key?.join(" "),
  ].join(" ");
}

/** Ids of the nodes that match, or null when nothing is filtered. */
export function matchingNodes(
  nodes: Iterable<PlanNode>,
  query: string,
  filter: NodeFilter,
  findingsByNode: ReadonlyMap<number, Finding[]>,
): Set<number> | null {
  if (query.trim() === "" && filter === "all") return null;
  const ids = new Set<number>();
  for (const node of nodes) {
    const passes =
      filter === "all" ||
      (filter === "findings" && findingsByNode.has(node.id)) ||
      (filter === "slow" && (node.self_time_pct ?? 0) >= SLOW_PCT) ||
      (filter === "estimates" && (estimateFactor(node) ?? 0) >= ESTIMATE_OFF);
    if (passes && matches(query, nodeText(node))) ids.add(node.id);
  }
  return ids;
}

/** The matches plus everything above them, so the tree still shows where they are. */
export function withAncestors(ids: ReadonlySet<number>, parents: Map<number, PlanNode>): Set<number> {
  const all = new Set<number>();
  for (const id of ids) {
    all.add(id);
    for (const ancestor of ancestorIds(id, parents)) all.add(ancestor);
  }
  return all;
}

export function filterFindings(
  findings: Finding[],
  query: string,
  severities: ReadonlySet<Severity>, // empty = all
  nodes: ReadonlyMap<number, PlanNode>,
): Finding[] {
  return findings.filter((f) => {
    if (severities.size > 0 && !severities.has(f.severity)) return false;
    const node = nodes.get(f.node_id);
    const where = node ? `#${node.id} ${nodeTitle(node)} ${nodeTarget(node)}` : "";
    return matches(query, [f.title, f.message, f.suggestion, f.rule_id, f.sql_suggestion, where].join(" "));
  });
}
