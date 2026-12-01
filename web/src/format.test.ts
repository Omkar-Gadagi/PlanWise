import { describe, expect, it } from "vitest";
import { errorMessage } from "./api";
import { estimateFactor, fmtKb, fmtMs, nodeTarget, nodeTitle } from "./format";
import type { PlanNode } from "./types";

const base: PlanNode = {
  id: 1,
  node_type: "Seq Scan",
  startup_cost: 0,
  total_cost: 1,
  plan_rows: 1,
  plan_width: 8,
  children: [],
};

describe("format", () => {
  it.each([
    [0.047, "0.047 ms"],
    [72.655, "72.7 ms"],
    [1004.3, "1.00 s"],
    [undefined, "–"],
  ])("fmtMs(%s) = %s", (ms, text) => {
    expect(fmtMs(ms)).toBe(text);
  });

  it("formats kilobytes", () => {
    expect(fmtKb(512)).toBe("512 kB");
    expect(fmtKb(11128)).toBe("10.9 MB");
  });

  it("names parallel nodes like EXPLAIN text output does", () => {
    expect(nodeTitle({ ...base, parallel_aware: true })).toBe("Parallel Seq Scan");
    expect(nodeTarget({ ...base, relation_name: "events", alias: "e" })).toBe("on events e");
    expect(nodeTarget({ ...base, relation_name: "orders", alias: "orders" })).toBe("on orders");
  });

  it("computes how far off the estimate is", () => {
    expect(estimateFactor({ ...base, plan_rows: 1, actual_rows: 15000, actual_loops: 2 })).toBe(15000);
    expect(estimateFactor({ ...base, plan_rows: 1000, actual_rows: 10, actual_loops: 1 })).toBe(-100);
    expect(estimateFactor(base)).toBeUndefined(); // not analyzed
  });
});

describe("errorMessage", () => {
  it("uses PlanWise's {detail, code} errors", () => {
    expect(errorMessage({ detail: "only one statement is allowed", code: "x" }, 422)).toBe(
      "only one statement is allowed",
    );
  });

  it("flattens FastAPI validation errors", () => {
    const body = { detail: [{ loc: ["body", "sql"], msg: "Field required" }] };
    expect(errorMessage(body, 422)).toBe("sql: Field required");
  });

  it("falls back to the status code", () => {
    expect(errorMessage(null, 502)).toBe("Request failed (HTTP 502)");
  });
});
