import { describe, expect, it } from "vitest";
import { comparePlans } from "./compare";
import { toMarkdown } from "./report";
import type { Finding, PlanAnalysis, PlanNode } from "./types";

const node = (id: number, extra: Partial<PlanNode> = {}): PlanNode => ({
  id,
  node_type: "Seq Scan",
  startup_cost: 0,
  total_cost: 1,
  plan_rows: 1,
  plan_width: 4,
  children: [],
  ...extra,
});
const finding = (rule_id: string, node_id = 1, extra: Partial<Finding> = {}): Finding => ({
  rule_id,
  node_id,
  severity: "warning",
  title: rule_id,
  message: "m",
  suggestion: "s",
  ...extra,
});
function plan(cost: number, ms?: number, findings: Finding[] = [], tree = node(1)): PlanAnalysis {
  return {
    summary: {
      analyzed: ms !== undefined,
      generic_plan: false,
      execution_time_ms: ms,
      total_cost: cost,
      node_count: 1,
      finding_counts: { critical: 0, warning: findings.length, info: 0 },
    },
    tree,
    findings,
  };
}

describe("comparePlans", () => {
  it.each([
    ["faster", plan(1, 100), plan(1, 20), "better", "5.0× faster"],
    ["slower", plan(1, 20), plan(1, 100), "worse", "5.0× slower"],
    ["within normal variation", plan(1, 100), plan(1, 104), "same", "About the same speed"],
    ["much faster", plan(1, 1000), plan(1, 0.5), "better", "2,000× faster"],
    ["never run", plan(100), plan(10), "better", "10× cheaper (estimated, not run)"],
    ["run only once", plan(100, 50), plan(100), "same", "About the same cost"],
    ["zero time", plan(1, 0), plan(1, 5), "same", "About the same speed"],
  ])("%s", (_, before, after, verdict, headline) => {
    expect(comparePlans(before, after)).toMatchObject({ verdict, headline });
  });

  it("matches findings by rule and table, not by node number", () => {
    const orders = (id: number) => node(id, { relation_name: "orders" });
    const before = plan(1, 1, [finding("SEQ_SCAN_LARGE", 2), finding("TEMP_IO")], node(1, { children: [orders(2)] }));
    const after = plan(
      1,
      1,
      [finding("SEQ_SCAN_LARGE", 3), finding("LOSSY_BITMAP")],
      node(1, { children: [node(2, { children: [orders(3)] })] }),
    );
    const result = comparePlans(before, after);
    expect(result.fixed.map((f) => f.rule_id)).toEqual(["TEMP_IO"]);
    expect(result.introduced.map((f) => f.rule_id)).toEqual(["LOSSY_BITMAP"]);
  });

  it("compares blocks only when both plans have them", () => {
    const io = plan(1, 1, [], node(1, { shared_hit_blocks: 10, shared_read_blocks: 5 }));
    expect(comparePlans(io, io).metrics.map((m) => m.label)).toContain("Blocks read");
    expect(comparePlans(io, plan(1, 1)).metrics.map((m) => m.label)).not.toContain("Blocks read");
  });
});

describe("toMarkdown", () => {
  it("contains the query, findings, fix and plan", () => {
    const scan = finding("SEQ_SCAN_LARGE", 1, { sql_suggestion: "CREATE INDEX ON orders (a);" });
    const text = toMarkdown(plan(5, 12.34, [scan], node(1, { relation_name: "orders" })), "SELECT 1");
    for (const part of ["```sql\nSELECT 1\n```", "12.3 ms", "CREATE INDEX ON orders (a);", "#1 Seq Scan on orders"]) {
      expect(text).toContain(part);
    }
  });

  it("cannot be broken by what is in the query or plan", () => {
    const evil = finding("R", 1, { message: "filter <img src=x onerror=1> *bold* `code`" });
    const text = toMarkdown(plan(1, 1, [evil]), "SELECT '```' -- ````");
    expect(text).toContain("`````sql\n");
    expect(text).toContain("\\<img src=x onerror=1\\>");
  });
});
