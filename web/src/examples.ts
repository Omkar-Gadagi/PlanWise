// Example scenarios, read straight from docs/example-queries.sql (the same file the backend
// tests and the fixture capture script use), so the UI can never drift out of sync.
// The captured plan JSON for each scenario powers "Paste plan" mode without a database.

import queriesFile from "../../docs/example-queries.sql?raw";

export interface Example {
  name: string;
  label: string;
  expects: string[];
  description: string;
  sql: string;
  analyze: boolean;
  settings: Record<string, string>;
  plan?: unknown; // captured EXPLAIN output, if a fixture exists
}

const fixtures = import.meta.glob("../../tests/fixtures/plans/*.json", {
  eager: true,
  import: "default",
}) as Record<string, unknown>;

const LABELS: Record<string, string> = {
  seq_scan_large: "Large seq scan",
  good_index_scan: "Healthy index scan",
  stale_stats_nested_loop: "Stale stats → nested loop",
  sort_spill_disk: "Sort spills to disk",
  hash_multi_batch: "Multi-batch hash join",
  lossy_bitmap: "Lossy bitmap scan",
  heap_fetches: "Heap fetches",
  parallel_not_launched: "Workers not launched",
  generic_plan_placeholder: "$1 generic plan",
};

const SET_LOCAL = /^SET LOCAL\s+(\w+)\s*=\s*'?([^']*?)'?$/i;
const EXPLAIN = /^EXPLAIN\s*\(([^)]*)\)\s*([\s\S]*)$/i;

export function parseExamples(text: string, plans: Record<string, unknown> = {}): Example[] {
  const blocks = text.split(/^-- @name:[ \t]*/m).slice(1);
  return blocks.map((block) => {
    const [firstLine = "", ...rest] = block.split(/\r?\n/);
    const name = firstLine.trim();
    const comments = rest.filter((l) => l.trim().startsWith("--"));
    const code = rest.filter((l) => !l.trim().startsWith("--")).join("\n");

    const expectsLine = comments.find((l) => l.includes("@expects:")) ?? "";
    const expectsText = expectsLine.split("@expects:")[1]?.trim() ?? "none";
    const expects = expectsText === "none" ? [] : expectsText.split(",").map((s) => s.trim());
    const description = comments
      .filter((l) => !l.includes("@expects:"))
      .map((l) => l.replace(/^\s*--\s?/, ""))
      .join(" ")
      .replace(/\s+/g, " ")
      .trim();

    const example: Example = {
      name,
      label: LABELS[name] ?? name.replace(/_/g, " "),
      expects,
      description,
      sql: "",
      analyze: false,
      settings: {},
      plan: plans[name],
    };
    for (const raw of code.split(";")) {
      const stmt = raw.trim();
      if (!stmt || /^(BEGIN( READ ONLY)?|ROLLBACK)$/i.test(stmt)) continue;
      const setting = SET_LOCAL.exec(stmt.replace(/\s+/g, " "));
      const explain = EXPLAIN.exec(stmt);
      if (setting) {
        example.settings[setting[1]!] = setting[2]!;
      } else if (explain) {
        example.analyze = /\bANALYZE\b/i.test(explain[1]!);
        example.sql = explain[2]!.trim();
      }
    }
    return example;
  });
}

function fixturesByName(): Record<string, unknown> {
  const byName: Record<string, unknown> = {};
  for (const [path, plan] of Object.entries(fixtures)) {
    const name = path.split("/").pop()!.replace(/\.json$/, "");
    if (name !== "index") byName[name] = plan;
  }
  return byName;
}

export const EXAMPLES: Example[] = parseExamples(queriesFile, fixturesByName());

/** "name = value" lines <-> settings object (the settings textarea format). */
export function settingsToText(settings: Record<string, string>): string {
  return Object.entries(settings)
    .map(([k, v]) => `${k} = ${v}`)
    .join("\n");
}

export function parseSettings(text: string): { settings: Record<string, string>; invalid: string[] } {
  const settings: Record<string, string> = {};
  const invalid: string[] = []; // never ignored: the user would trust a result without the setting
  for (const line of text.split(/\r?\n/)) {
    if (line.trim() === "") continue;
    const match = /^\s*(?:SET\s+(?:LOCAL\s+)?)?([\w.]+)\s*(?:=|\s+TO\s+)\s*'?([^']*?)'?\s*;?\s*$/i.exec(line);
    if (match?.[1] && match[2]) settings[match[1]] = match[2];
    else invalid.push(line.trim());
  }
  return { settings, invalid };
}
