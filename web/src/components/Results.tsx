import { useMemo, useState } from "react";
import { allIds, ancestorIds, parentMap } from "../tree";
import type { Finding, PlanAnalysis, PlanNode } from "../types";
import { AiPanel } from "./AiPanel";
import { FindingsList } from "./FindingsList";
import { NodeDetails } from "./NodeDetails";
import { PlanTree } from "./PlanTree";
import { SummaryBar } from "./SummaryBar";

export function Results({ analysis }: { analysis: PlanAnalysis }) {
  const { tree, findings, summary } = analysis;

  const nodes = useMemo(() => {
    const map = new Map<number, PlanNode>();
    for (const id of allIds(tree)) map.set(id, findNode(tree, id)!);
    return map;
  }, [tree]);
  const parents = useMemo(() => parentMap(tree), [tree]);
  const findingsByNode = useMemo(() => {
    const map = new Map<number, Finding[]>();
    for (const f of findings) map.set(f.node_id, [...(map.get(f.node_id) ?? []), f]);
    return map;
  }, [findings]);

  // Start fully expanded (plans are usually small) with the most important node selected:
  // the node of the first (most severe) finding, else the slowest node, else the root.
  const [expanded, setExpanded] = useState<Set<number>>(() => new Set(allIds(tree)));
  const [selectedId, setSelectedId] = useState<number>(
    () => findings[0]?.node_id ?? summary.slowest_node_id ?? tree.id,
  );
  const [focusRequest, setFocusRequest] = useState(0);

  function toggle(id: number, open?: boolean) {
    setExpanded((prev) => {
      const next = new Set(prev);
      const shouldOpen = open ?? !next.has(id);
      if (shouldOpen) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  // Clicking a finding: open its ancestors so the node is visible, select it, focus it.
  function showNode(id: number) {
    setExpanded((prev) => new Set([...prev, ...ancestorIds(id, parents)]));
    setSelectedId(id);
    setFocusRequest((n) => n + 1);
  }

  const selected = nodes.get(selectedId) ?? tree;

  return (
    <div className="space-y-4">
      <SummaryBar summary={summary} />
      <AiPanel summary={analysis.ai_summary} warning={analysis.ai_warning} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <section aria-labelledby="plan-heading" className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="flex items-baseline justify-between border-b border-slate-200 px-4 py-3">
            <h2 id="plan-heading" className="font-semibold">
              Plan tree
            </h2>
            <p className="hidden text-xs text-slate-500 sm:block">
              {summary.analyzed ? "Bar = self time (time in the node itself). " : ""}
              Keyboard: ↑ ↓ move, ← → collapse/expand
            </p>
          </div>
          <div className="max-h-[32rem] overflow-auto px-2">
            <PlanTree
              root={tree}
              analyzed={summary.analyzed}
              expanded={expanded}
              selectedId={selectedId}
              focusRequest={focusRequest}
              findingsByNode={findingsByNode}
              onSelect={setSelectedId}
              onToggle={toggle}
            />
          </div>
          <NodeDetails node={selected} />
        </section>
        <section aria-labelledby="findings-heading">
          <h2 id="findings-heading" className="mb-3 font-semibold">
            Findings <span className="font-normal text-slate-500">({findings.length})</span>
          </h2>
          <FindingsList findings={findings} nodes={nodes} selectedId={selectedId} onShowNode={showNode} />
        </section>
      </div>
    </div>
  );
}

function findNode(root: PlanNode, id: number): PlanNode | undefined {
  const stack = [root];
  while (stack.length > 0) {
    const node = stack.pop()!;
    if (node.id === id) return node;
    stack.push(...node.children);
  }
  return undefined;
}
