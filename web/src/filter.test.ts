import { describe, expect, it } from "vitest";
import { filterFindings, matchingNodes, withAncestors } from "./filter";
import { indexNodes, parentMap, visibleRows } from "./tree";
import type { Finding, PlanNode } from "./types";

const node = (id: number, extra: Partial<PlanNode> = {}): PlanNode => ({
  id,
  node_type: "Seq Scan",
  startup_cost: 0,
  total_cost: 1,
  plan_rows: 10,
  plan_width: 4,
  children: [],
  ...extra,
});
// 1 Hash Join > (2 Seq Scan on orders, 3 Hash > 4 Index Scan on customers)
const tree = node(1, {
  node_type: "Hash Join",
  hash_cond: "(o.customer_id = c.id)",
  self_time_pct: 60,
  children: [
    node(2, { relation_name: "orders", alias: "o", parallel_aware: true, actual_rows: 5000, actual_loops: 1, self_time_pct: 30 }),
    node(3, {
      node_type: "Hash",
      self_time_pct: 1,
      children: [node(4, { node_type: "Index Scan", relation_name: "customers", index_name: "customers_pkey", self_time_pct: 9 })],
    }),
  ],
});
const nodes = indexNodes(tree);
const finding = (node_id: number, extra: Partial<Finding> = {}): Finding => ({
  rule_id: "SEQ_SCAN_LARGE",
  severity: "critical",
  node_id,
  title: "Large scan",
  message: "reads a lot",
  suggestion: "add an index",
  ...extra,
});
const byNode = new Map([[2, [finding(2)]]]);
const ids = (query: string, filter: Parameters<typeof matchingNodes>[2] = "all") =>
  [...(matchingNodes(nodes.values(), query, filter, byNode) ?? ["not filtered"])].sort();

describe("matchingNodes", () => {
  it.each([
    ["", ["not filtered"]],
    ["   ", ["not filtered"]],
    ["ORDERS", [2]],
    ["parallel seq", [2]],
    ["orders seq", [2]], // words in any order
    ["customers_pkey", [4]],
    ["customer_id", [1]], // inside a condition
    ["#3", [3]],
    ["nothing like this", []],
    ["(", [1]], // not treated as a regular expression
  ])("search %j", (query, expected) => {
    expect(ids(query)).toEqual(expected);
  });

  it.each([
    ["findings", [2]],
    ["slow", [1, 2]],
    ["estimates", [2]],
  ] as const)("filter %s", (filter, expected) => {
    expect(ids("", filter)).toEqual(expected);
  });

  it("combines search and filter", () => {
    expect(ids("join", "slow")).toEqual([1]);
    expect(ids("customers", "slow")).toEqual([]);
  });
});

it("a filtered tree keeps the way to each match, even through closed nodes", () => {
  const only = withAncestors(new Set([4]), parentMap(tree));
  expect(visibleRows(tree, new Set(), only).map((r) => [r.node.id, r.depth])).toEqual([
    [1, 1],
    [3, 2],
    [4, 3],
  ]);
  expect(visibleRows(tree, new Set(), new Set())).toEqual([]);
});

describe("filterFindings", () => {
  const all = [finding(2), finding(4, { severity: "info", title: "Heap fetches", rule_id: "HEAP_FETCHES" })];
  const count = (query: string, severities: Finding["severity"][] = []) =>
    filterFindings(all, query, new Set(severities), nodes).length;

  it("searches text, rule and table", () => {
    expect([count(""), count("large"), count("heap_fetches"), count("customers"), count("index"), count("zzz")]).toEqual([
      2, 1, 1, 1, 2, 0,
    ]);
  });

  it("filters by severity, several at once", () => {
    expect([count("", ["critical"]), count("", ["critical", "info"]), count("", ["warning"])]).toEqual([1, 2, 0]);
    expect(count("heap", ["critical"])).toBe(0);
  });
});
