import { memo, useCallback, useEffect, useMemo, useRef, type KeyboardEvent } from "react";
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
  only: ReadonlySet<number> | null; // while filtering: the nodes to show
  matches: ReadonlySet<number> | null; // the ones that match; the rest only lead to them
  focusRequest: number; // bumps when something outside asks the tree to take focus
  findingsByNode: Map<number, Finding[]>;
  onSelect: (id: number) => void;
  onToggle: (id: number, open?: boolean) => void;
}

// With this many rows, the browser only draws the ones in view. Not for smaller plans, because
// rows outside the view would be blank when the page is printed or captured.
const LAZY_FROM = 300;
const NO_FINDINGS: Finding[] = []; // one shared value, so memo() sees "unchanged"

/**
 * The plan as an accessible tree (WAI-ARIA tree view pattern):
 * - role="tree" / "treeitem" with aria-level, aria-expanded, aria-selected
 * - roving tabindex: only the selected row is in the Tab order; arrows move inside
 * - selection follows focus, and the details panel shows the selected node
 */
export function PlanTree(props: Props) {
  const { root, only, matches, findingsByNode, onSelect, onToggle, analyzed } = props;
  const rows = useMemo(() => visibleRows(root, props.expanded, only), [root, props.expanded, only]);
  const expanded = only ?? props.expanded; // while filtering, everything shown is open
  // The selected node can be filtered out. One row must always be reachable with Tab.
  const selectedId = rows.some((r) => r.node.id === props.selectedId) ? props.selectedId : rows[0]?.node.id;
  // Deep plans are wider than the card: indent them fully and scroll sideways.
  const depth = rows.reduce((max, r) => Math.max(max, r.depth), 0);
  const rowRefs = useRef(new Map<number, HTMLLIElement>());
  const isFirstRender = useRef(true);

  // Move DOM focus to the selected row when asked (keyboard nav, or a finding was clicked).
  useEffect(() => {
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return; // don't steal focus when results first appear
    }
    const el = rowRefs.current.get(props.selectedId);
    el?.focus();
    el?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [props.selectedId, props.focusRequest]);

  const register = useCallback((id: number, el: HTMLLIElement | null) => {
    if (el) rowRefs.current.set(id, el);
    else rowRefs.current.delete(id);
  }, []);

  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    if (selectedId === undefined) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (!only) onToggle(selectedId);
      return;
    }
    const result = treeKey(event.key, selectedId, rows, expanded);
    if (result.kind === "none") return;
    event.preventDefault();
    if (result.kind === "focus") onSelect(result.id);
    if (result.kind === "expand") onToggle(result.id, true);
    if (result.kind === "collapse") {
      // Nothing can be closed while filtering, so Left simply goes to the parent.
      const parentId = rows.find((r) => r.node.id === result.id)?.parentId;
      if (!only) onToggle(result.id, false);
      else if (parentId !== undefined) onSelect(parentId);
    }
  }

  return (
    <ul
      role="tree"
      aria-label="Query plan"
      onKeyDown={onKeyDown}
      className="space-y-0.5 py-2"
      // Ordinary plans fit a phone; deep ones get room for their text beside the indentation.
      style={{ minWidth: `${depth * 1.1 + (depth > 7 ? 30 : 13)}rem` }}
    >
      {rows.map(({ node, depth }) => (
        <TreeItem
          key={node.id}
          node={node}
          depth={depth}
          isOpen={expanded.has(node.id)}
          selected={node.id === selectedId}
          lazy={rows.length > LAZY_FROM}
          dimmed={matches !== null && !matches.has(node.id)}
          analyzed={analyzed}
          findings={findingsByNode.get(node.id) ?? NO_FINDINGS}
          register={register}
          onSelect={onSelect}
          onToggle={onToggle}
        />
      ))}
    </ul>
  );
}

interface TreeItemProps {
  node: PlanNode;
  depth: number;
  isOpen: boolean;
  selected: boolean;
  lazy: boolean;
  dimmed: boolean;
  analyzed: boolean;
  findings: Finding[];
  register: (id: number, el: HTMLLIElement | null) => void;
  onSelect: (id: number) => void;
  onToggle: (id: number) => void;
}

/** memo: moving the selection redraws two rows, not all of them (plans can have thousands). */
const TreeItem = memo(function TreeItem(props: TreeItemProps) {
  const { node, depth, isOpen, selected, register, onSelect } = props;
  const ref = useCallback((el: HTMLLIElement | null) => register(node.id, el), [register, node.id]);
  return (
    <li
      ref={ref}
      role="treeitem"
      aria-level={depth}
      aria-expanded={node.children.length > 0 ? isOpen : undefined}
      aria-selected={selected}
      tabIndex={selected ? 0 : -1}
      onClick={() => onSelect(node.id)}
      className={`cursor-pointer rounded-xl border outline-offset-[-2px] transition-colors ${props.dimmed ? "border-dashed" : ""} ${
        props.lazy ? "[contain-intrinsic-size:auto_3.6rem] [content-visibility:auto]" : ""
      } ${
        selected ? "border-accent/40 bg-accent/10" : "border-transparent hover:bg-raised"
      }`}
    >
      <NodeRow
        node={node}
        depth={depth}
        hasChildren={node.children.length > 0}
        isOpen={isOpen}
        dimmed={props.dimmed}
        analyzed={props.analyzed}
        findings={props.findings}
        onToggle={() => props.onToggle(node.id)}
      />
    </li>
  );
});

function NodeRow(props: {
  node: PlanNode;
  depth: number;
  hasChildren: boolean;
  isOpen: boolean;
  dimmed: boolean;
  analyzed: boolean;
  findings: Finding[];
  onToggle: () => void;
}) {
  const { node, depth, hasChildren, isOpen, analyzed, findings } = props;
  const counts = new Map<Severity, number>();
  for (const f of findings) counts.set(f.severity, (counts.get(f.severity) ?? 0) + 1);
  const target = nodeTarget(node);
  const indent = (depth - 1) * 1.1 + 0.4;

  return (
    <div className="flex items-start gap-2 py-2.5 pr-3" style={{ paddingLeft: `${indent}rem` }}>
      {/* The chevron is a mouse convenience; keyboard users use Left/Right on the row. */}
      <span
        aria-hidden="true"
        onClick={(e) => {
          if (!hasChildren) return;
          e.stopPropagation();
          props.onToggle();
        }}
        className={`mt-px grid size-5 shrink-0 place-items-center rounded-md text-muted ${
          hasChildren ? "hover:bg-raised hover:text-fg" : "invisible"
        }`}
      >
        <ChevronIcon className={`size-4 transition-transform ${isOpen ? "rotate-90" : ""}`} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span className="font-mono text-xs text-muted">#{node.id}</span>
          <span className={props.dimmed ? "text-muted" : "font-semibold"}>{nodeTitle(node)}</span>
          {target && <span className="min-w-0 truncate text-muted">{target}</span>}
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
  // Only "more than planned" is marked: fewer rows are normal below a LIMIT, and the rules
  // engine decides when they are a problem.
  const off = factor !== undefined && factor >= 10;
  return (
    <p className="mt-0.5 text-xs text-muted tabular-nums">
      {analyzed && node.actual_rows !== undefined ? (
        <>
          {node.actual_loops ? `${fmtInt(node.actual_rows)} rows` : "Never executed"}
          {(node.actual_loops ?? 0) > 1 && ` × ${fmtInt(node.actual_loops)} loops`}, planned {fmtInt(node.plan_rows)}
          {off && <span className="ml-1.5 font-semibold text-warning">{fmtInt(factor)}× more than planned</span>}
        </>
      ) : (
        <>about {fmtInt(node.plan_rows)} rows, cost {fmtInt(node.total_cost)}</>
      )}
    </p>
  );
}

function SelfTime({ node }: { node: PlanNode }) {
  const pct = node.self_time_pct ?? 0;
  const color = pct >= 30 ? "bg-critical" : pct >= 10 ? "bg-warning" : "bg-accent";
  return (
    <div className="w-24 shrink-0 text-right sm:w-32">
      <div className="text-xs font-medium tabular-nums">
        <span className="sr-only">self time </span>
        {fmtMs(node.self_time_ms)}
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-fg/10" aria-hidden="true">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <span className="sr-only">{pct.toFixed(0)}% of the total</span>
    </div>
  );
}
