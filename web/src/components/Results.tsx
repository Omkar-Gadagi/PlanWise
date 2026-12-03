import { useCallback, useMemo, useState } from "react";
import { comparePlans } from "../compare";
import { matchingNodes, withAncestors, type NodeFilter } from "../filter";
import { toMarkdown } from "../report";
import { allIds, ancestorIds, indexNodes, initiallyExpanded, parentMap } from "../tree";
import type { Finding, PlanAnalysis } from "../types";
import { AiPanel } from "./AiPanel";
import { ComparisonCard } from "./ComparisonCard";
import { CopyButton } from "./CopyButton";
import { FindingsList } from "./FindingsList";
import { NodeDetails } from "./NodeDetails";
import { PlanTree } from "./PlanTree";
import { SearchBox } from "./SearchBox";
import { SummaryBar } from "./SummaryBar";

const NODE_FILTERS: { id: NodeFilter; label: string; needsRun?: boolean }[] = [
  { id: "all", label: "All" },
  { id: "findings", label: "With findings" },
  { id: "slow", label: "Slow", needsRun: true },
  { id: "estimates", label: "Bad estimates", needsRun: true },
];

/** One finished analysis, with what it was about. */
export interface Run {
  id: number;
  label: string;
  sql?: string;
  analysis: PlanAnalysis;
}

interface Props {
  run: Run;
  baseline: Run | null;
  onBaseline: (run: Run | null) => void;
}

export function Results({ run, baseline, onBaseline }: Props) {
  const { analysis } = run;
  const { tree, findings, summary } = analysis;

  const nodes = useMemo(() => indexNodes(tree), [tree]);
  const parents = useMemo(() => parentMap(tree), [tree]);
  const findingsByNode = useMemo(() => {
    const map = new Map<number, Finding[]>();
    for (const f of findings) {
      const list = map.get(f.node_id);
      if (list) list.push(f);
      else map.set(f.node_id, [f]);
    }
    return map;
  }, [findings]);
  const isBaseline = baseline?.id === run.id;
  const comparison = useMemo(
    () => (baseline && baseline.id !== run.id ? comparePlans(baseline.analysis, analysis) : null),
    [baseline, run.id, analysis],
  );

  // Start with the most important node selected: the node of the first (most severe) finding,
  // else the slowest node, else the root.
  const [selectedId, setSelectedId] = useState<number>(
    () => findings[0]?.node_id ?? summary.slowest_node_id ?? tree.id,
  );
  const [expanded, setExpanded] = useState<Set<number>>(
    () => new Set([...initiallyExpanded(tree), ...ancestorIds(selectedId, parents)]),
  );
  const [focusRequest, setFocusRequest] = useState(0);
  const [query, setQuery] = useState("");
  const [nodeFilter, setNodeFilter] = useState<NodeFilter>("all");
  const matches = useMemo(
    () => matchingNodes(nodes.values(), query, nodeFilter, findingsByNode),
    [nodes, query, nodeFilter, findingsByNode],
  );
  const only = useMemo(() => (matches ? withAncestors(matches, parents) : null), [matches, parents]);

  function showAllNodes() {
    setQuery("");
    setNodeFilter("all");
  }

  const toggle = useCallback((id: number, open?: boolean) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      const shouldOpen = open ?? !next.has(id);
      if (shouldOpen) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  // Clicking a finding: open its ancestors so the node is visible, select it, focus it.
  function showNode(id: number) {
    if (only && !only.has(id)) showAllNodes(); // a filter must not hide what was asked for
    setExpanded((prev) => new Set([...prev, ...ancestorIds(id, parents)]));
    setSelectedId(id);
    setFocusRequest((n) => n + 1);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="min-w-0 truncate text-lg font-semibold tracking-tight">{run.label}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onBaseline(isBaseline ? null : run)}
            aria-pressed={isBaseline}
            className="btn aria-pressed:border-accent aria-pressed:bg-accent/15"
          >
            {isBaseline ? "Baseline set" : "Compare with next run"}
          </button>
          <CopyButton text={() => toMarkdown(analysis, run.sql)} label="Copy report" />
        </div>
      </div>
      {isBaseline && (
        <p role="status" className="text-sm text-muted">
          Now change something, such as adding the index, and run it again. PlanWise will show the difference.
        </p>
      )}
      {comparison && baseline && (
        <ComparisonCard comparison={comparison} baselineLabel={baseline.label} onClear={() => onBaseline(null)} />
      )}
      <SummaryBar summary={summary} />
      <AiPanel summary={analysis.ai_summary} warning={analysis.ai_warning} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <section aria-labelledby="plan-heading" className="glass overflow-hidden">
          <div className="flex items-center justify-between gap-4 px-5 pt-5 pb-2">
            <h3 id="plan-heading" className="font-semibold">
              Plan
            </h3>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={matches !== null}
                onClick={() => setExpanded(new Set(allIds(tree)))}
                className="btn py-1"
              >
                Open all
              </button>
              <button
                type="button"
                disabled={matches !== null}
                onClick={() => {
                  setExpanded(new Set());
                  setSelectedId(tree.id); // the selected row must stay visible
                }}
                className="btn py-1"
              >
                Close all
              </button>
            </div>
          </div>
          {nodes.size > 1 && (
            <div className="flex flex-wrap items-center gap-2 px-5 pt-1 pb-3">
              <SearchBox
                label="Search the plan"
                placeholder="Search nodes, tables, indexes"
                value={query}
                onChange={setQuery}
              />
              <div role="group" aria-label="Filter nodes" className="flex flex-wrap gap-1.5">
                {NODE_FILTERS.filter((f) => summary.analyzed || !f.needsRun).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    aria-pressed={nodeFilter === f.id}
                    onClick={() => setNodeFilter(f.id)}
                    className="btn aria-pressed:border-accent aria-pressed:bg-accent/15"
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <p role="status" className={matches ? "w-full text-xs text-muted" : "sr-only"}>
                {matches ? `${matches.size} of ${nodes.size} nodes match` : ""}
              </p>
            </div>
          )}
          {matches?.size === 0 && (
            <div className="px-5 pb-5 text-sm">
              <p className="text-muted">No node matches.</p>
              <button type="button" onClick={showAllNodes} className="btn mt-3">
                Show all nodes
              </button>
            </div>
          )}
          <div className="scroll max-h-[34rem] px-2 pb-2" hidden={matches?.size === 0}>
            <PlanTree
              root={tree}
              analyzed={summary.analyzed}
              expanded={expanded}
              only={only}
              matches={matches}
              selectedId={selectedId}
              focusRequest={focusRequest}
              findingsByNode={findingsByNode}
              onSelect={setSelectedId}
              onToggle={toggle}
            />
          </div>
          <NodeDetails node={nodes.get(selectedId) ?? tree} />
        </section>
        <section aria-labelledby="findings-heading">
          <h3 id="findings-heading" className="mb-3 px-1 font-semibold">
            Findings <span className="font-normal text-muted">({findings.length})</span>
          </h3>
          <FindingsList findings={findings} nodes={nodes} selectedId={selectedId} onShowNode={showNode} />
        </section>
      </div>
    </div>
  );
}
