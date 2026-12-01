import { useEffect, useMemo, useRef, type KeyboardEvent } from "react";
import { estimateFactor, fmtInt, fmtMs, nodeTarget, nodeTitle } from "../format";
import { treeKey, visibleRows } from "../tree";
import type { Finding, PlanNode, Severity } from "../types";
import { ChevronIcon } from "./icons";
import { SEVERITIES, SeverityBadge } from "./SeverityBadge";

interface Props {
  root: PlanNode;
  analyzed: boolean;
  expanded: ReadonlySet<number>;
  selectedId: number;
  focusRequest: number; // bumps when something outside asks the tree to take focus
  findingsByNode: Map<number, Finding[]>;
  onSelect: (id: number) => void;
  onToggle: (id: number, open?: boolean) => void;
}

/**
 * The plan as an accessible tree (WAI-ARIA tree view pattern):
 * - role="tree" / "treeitem" with aria-level, aria-expanded, aria-selected
 * - roving tabindex: only the selected row is in the Tab order; arrows move inside
 * - selection follows focus, and the details panel shows the selected node
 */
export function PlanTree(props: Props) {
  const { root, expanded, selectedId, findingsByNode, onSelect, onToggle, analyzed } = props;
  const rows = useMemo(() => visibleRows(root, expanded), [root, expanded]);
  const rowRefs = useRef(new Map<number, HTMLLIElement>());
  const isFirstRender = useRef(true);

  // Move DOM focus to the selected row when asked (keyboard nav, or a finding was clicked).
  useEffect(() => {
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return; // don't steal focus when results first appear
    }
    const el = rowRefs.current.get(selectedId);
    el?.focus();
    el?.scrollIntoView({ block: "nearest" });
  }, [selectedId, props.focusRequest]);

  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onToggle(selectedId);
      return;
    }
    const result = treeKey(event.key, selectedId, rows, expanded);
    if (result.kind === "none") return;
    event.preventDefault();
    if (result.kind === "focus") onSelect(result.id);
    if (result.kind === "expand") onToggle(result.id, true);
    if (result.kind === "collapse") onToggle(result.id, false);
  }

  return (
    <ul role="tree" aria-label="Query plan" onKeyDown={onKeyDown} className="py-1">
      {rows.map(({ node, depth }) => {
        const hasChildren = node.children.length > 0;
        const isOpen = expanded.has(node.id);
        const selected = node.id === selectedId;
        const nodeFindings = findingsByNode.get(node.id) ?? [];
        return (
          <li
            key={node.id}
            ref={(el) => {
              if (el) rowRefs.current.set(node.id, el);
              else rowRefs.current.delete(node.id);
            }}
            role="treeitem"
            aria-level={depth}
            aria-expanded={hasChildren ? isOpen : undefined}
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onSelect(node.id)}
            className={`group cursor-pointer rounded-md outline-offset-[-2px] ${
              selected ? "bg-teal-50 ring-1 ring-teal-300" : "hover:bg-slate-50"
            }`}
          >
            <NodeRow
              node={node}
              depth={depth}
              hasChildren={hasChildren}
              isOpen={isOpen}
              analyzed={analyzed}
              findings={nodeFindings}
              onToggle={() => onToggle(node.id)}
            />
          </li>
        );
      })}
    </ul>
  );
}

function NodeRow(props: {
  node: PlanNode;
  depth: number;
  hasChildren: boolean;
  isOpen: boolean;
  analyzed: boolean;
  findings: Finding[];
  onToggle: () => void;
}) {
  const { node, depth, hasChildren, isOpen, analyzed, findings } = props;
  const counts = new Map<Severity, number>();
  for (const f of findings) counts.set(f.severity, (counts.get(f.severity) ?? 0) + 1);
  const target = nodeTarget(node);

  return (
    <div className="flex items-start gap-2 py-1.5 pr-2" style={{ paddingLeft: `${(depth - 1) * 1.25 + 0.25}rem` }}>
      {/* The chevron is a mouse convenience; keyboard users use Left/Right on the row. */}
      <span
        aria-hidden="true"
        onClick={(e) => {
          if (!hasChildren) return;
          e.stopPropagation();
          props.onToggle();
        }}
        className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded text-slate-500 ${
          hasChildren ? "hover:bg-slate-200" : "invisible"
        }`}
      >
        <ChevronIcon className={`size-4 transition-transform ${isOpen ? "rotate-90" : ""}`} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span className="font-mono text-xs text-slate-400">#{node.id}</span>
          <span className="font-semibold text-slate-900">{nodeTitle(node)}</span>
          {target && <span className="truncate text-sm text-slate-600">{target}</span>}
          {SEVERITIES.filter((s) => counts.has(s)).map((s) => (
            <SeverityBadge key={s} severity={s} count={counts.get(s)} compact />
          ))}
        </div>
        <RowsLine node={node} analyzed={analyzed} />
      </div>
      {analyzed && <SelfTime node={node} />}
    </div>
  );
}

function RowsLine({ node, analyzed }: { node: PlanNode; analyzed: boolean }) {
  const factor = estimateFactor(node);
  const off = factor !== undefined && Math.abs(factor) >= 10;
  return (
    <p className="text-xs tabular-nums text-slate-500">
      rows: est {fmtInt(node.plan_rows)}
      {analyzed && node.actual_rows !== undefined && (
        <>
          {" · "}actual {node.actual_loops ? fmtInt(node.actual_rows) : "never executed"}
          {(node.actual_loops ?? 0) > 1 && ` × ${fmtInt(node.actual_loops)} loops`}
          {off && (
            <span className="ml-1 font-semibold text-amber-700">
              ({fmtInt(Math.abs(factor))}× {factor > 0 ? "more" : "fewer"} than estimated)
            </span>
          )}
        </>
      )}
    </p>
  );
}

function SelfTime({ node }: { node: PlanNode }) {
  const pct = node.self_time_pct ?? 0;
  const color = pct >= 30 ? "bg-rose-500" : pct >= 10 ? "bg-amber-400" : "bg-teal-500";
  return (
    <div className="w-28 shrink-0 pt-0.5 text-right sm:w-36">
      <div className="text-xs tabular-nums text-slate-700">
        {fmtMs(node.self_time_ms)} <span className="text-slate-400">({pct.toFixed(1)}%)</span>
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-200" aria-hidden="true">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <span className="sr-only">self time</span>
    </div>
  );
}
