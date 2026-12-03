// A Markdown report of an analysis, to paste into an issue, pull request or chat.

import { estimateFactor, fmtInt, fmtMs, nodeTarget, nodeTitle } from "./format";
import { visibleRows, allIds } from "./tree";
import type { PlanAnalysis } from "./types";

const MAX_NODES = 100;

export function toMarkdown(analysis: PlanAnalysis, sql?: string): string {
  const { summary, findings, tree } = analysis;
  const lines = ["# PlanWise report", ""];
  if (sql?.trim()) lines.push(...fence(sql.trim(), "sql"), "");

  const c = summary.finding_counts;
  lines.push(
    `- **Findings:** ${c.critical} critical, ${c.warning} warning, ${c.info} info`,
    `- **Execution time:** ${summary.analyzed ? fmtMs(summary.execution_time_ms) : "not run (planner estimates only)"}`,
    `- **Planner cost:** ${fmtInt(summary.total_cost)}`,
    "",
  );

  if (findings.length > 0) lines.push("## Findings", "");
  findings.forEach((f, i) => {
    lines.push(`${i + 1}. **${f.severity.toUpperCase()}: ${text(f.title)}** (\`${f.rule_id}\`)`);
    lines.push(`   ${text(f.message)}`, "", `   **Fix:** ${text(f.suggestion)}`);
    if (f.sql_suggestion) lines.push("", ...fence(f.sql_suggestion, "sql").map((l) => `   ${l}`));
    lines.push("");
  });
  if (analysis.ai_summary) lines.push("## Explanation (written by AI)", "", text(analysis.ai_summary), "");

  const rows = visibleRows(tree, new Set(allIds(tree)));
  const plan = rows.slice(0, MAX_NODES).map(({ node, depth }) => {
    const actual = node.actual_rows === undefined ? "" : `, actual ${fmtInt(node.actual_rows)} × ${fmtInt(node.actual_loops)}`;
    const factor = estimateFactor(node);
    const off = factor !== undefined && factor >= 10 ? " (!)" : "";
    const time = node.self_time_ms === undefined ? "" : `, self ${fmtMs(node.self_time_ms)}`;
    return `${"  ".repeat(depth - 1)}#${node.id} ${nodeTitle(node)} ${nodeTarget(node)}`.trimEnd() +
      `  [rows est ${fmtInt(node.plan_rows)}${actual}${off}${time}]`;
  });
  if (rows.length > MAX_NODES) plan.push(`... ${rows.length - MAX_NODES} more nodes`);
  lines.push("## Plan", "", ...fence(plan.join("\n"), "text"), "");
  return lines.join("\n");
}

/** Plan text can contain anything: keep it from turning into HTML or formatting. */
function text(value: string): string {
  return value.replace(/[<>*_`|\\]/g, "\\$&");
}

/** A code block whose fence is longer than any run of backticks inside. */
function fence(code: string, language: string): string[] {
  const longest = Math.max(2, ...(code.match(/`+/g) ?? []).map((run) => run.length));
  const marks = "`".repeat(longest + 1);
  return [marks + language, ...code.split("\n"), marks];
}
