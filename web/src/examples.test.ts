import { describe, expect, it } from "vitest";
import { EXAMPLES, parseExamples, parseSettings, settingsToText } from "./examples";

describe("examples from docs/example-queries.sql", () => {
  it("loads every scenario with SQL, expectations and a captured plan", () => {
    expect(EXAMPLES.map((e) => e.name)).toContain("seq_scan_large");
    for (const example of EXAMPLES) {
      expect(example.sql, example.name).toMatch(/^(SELECT|WITH)/i);
      expect(example.sql, example.name).not.toMatch(/;\s*$/);
      expect(example.plan, `${example.name} has a fixture`).toBeDefined();
    }
  });

  it("reads analyze and SET LOCAL settings", () => {
    const hash = EXAMPLES.find((e) => e.name === "hash_multi_batch")!;
    expect(hash.analyze).toBe(true);
    expect(hash.settings).toEqual({ work_mem: "1MB" });
    expect(hash.expects).toContain("HASH_MULTI_BATCH");

    const generic = EXAMPLES.find((e) => e.name === "generic_plan_placeholder")!;
    expect(generic.analyze).toBe(false);
    expect(generic.sql).toContain("$1");
  });

  it("parses a minimal block", () => {
    const [example] = parseExamples(
      "-- @name: demo\n-- @expects: none\n-- A comment.\nBEGIN READ ONLY;\n" +
        "SET LOCAL work_mem = '64kB';\nEXPLAIN (ANALYZE, BUFFERS)\nSELECT 1;\nROLLBACK;\n",
    );
    expect(example).toMatchObject({
      name: "demo",
      expects: [],
      description: "A comment.",
      sql: "SELECT 1",
      analyze: true,
      settings: { work_mem: "64kB" },
    });
  });
});

describe("settings text <-> object", () => {
  it("round-trips", () => {
    const settings = { work_mem: "64kB", enable_seqscan: "off" };
    expect(parseSettings(settingsToText(settings))).toEqual({ settings, invalid: [] });
  });

  it("reports malformed lines instead of dropping them", () => {
    expect(parseSettings("work_mem 64kB\n\njit =\nenable_sort=off")).toEqual({
      settings: { enable_sort: "off" },
      invalid: ["work_mem 64kB", "jit ="],
    });
  });

  it("understands lines copied from psql", () => {
    expect(parseSettings("SET work_mem = '4MB';\nset local jit to off;").settings).toEqual({
      work_mem: "4MB",
      jit: "off",
    });
  });
});
