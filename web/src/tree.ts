// Pure tree helpers for the plan explorer: which rows are visible, and where the arrow
// keys move focus. Kept free of React so they are easy to unit-test (tree.test.ts).

import type { PlanNode } from "./types";

export interface VisibleRow {
  node: PlanNode;
  depth: number; // 1-based, matches aria-level
  parentId: number | undefined;
}

/**
 * Rows in display order: a node's children are shown only while it is expanded.
 * only: while searching, exactly these nodes are shown and nothing is closed.
 */
export function visibleRows(
  root: PlanNode,
  expanded: ReadonlySet<number>,
  only: ReadonlySet<number> | null = null,
): VisibleRow[] {
  const rows: VisibleRow[] = [];
  if (only && !only.has(root.id)) return rows;
  const stack: VisibleRow[] = [{ node: root, depth: 1, parentId: undefined }];
  while (stack.length > 0) {
    const row = stack.pop()!;
    rows.push(row);
    if (only || expanded.has(row.node.id)) {
      for (let i = row.node.children.length - 1; i >= 0; i--) {
        if (only && !only.has(row.node.children[i]!.id)) continue;
        stack.push({ node: row.node.children[i]!, depth: row.depth + 1, parentId: row.node.id });
      }
    }
  }
  return rows;
}

export function allIds(root: PlanNode): number[] {
  const ids: number[] = [];
  const stack = [root];
  while (stack.length > 0) {
    const node = stack.pop()!;
    ids.push(node.id);
    stack.push(...node.children);
  }
  return ids;
}

export function indexNodes(root: PlanNode): Map<number, PlanNode> {
  const nodes = new Map<number, PlanNode>();
  const stack = [root];
  while (stack.length > 0) {
    const node = stack.pop()!;
    nodes.set(node.id, node);
    stack.push(...node.children);
  }
  return nodes;
}

const OPEN_FULLY_UP_TO = 150;

/** Small plans start fully open. Huge ones would be a wall of text (and slow to draw), so
 *  they start with the first three levels. */
export function initiallyExpanded(root: PlanNode): number[] {
  const all = allIds(root);
  if (all.length <= OPEN_FULLY_UP_TO) return all;
  let level = [root];
  const ids: number[] = [];
  for (let depth = 0; depth < 2 && ids.length < OPEN_FULLY_UP_TO; depth++) {
    ids.push(...level.map((n) => n.id));
    level = level.flatMap((n) => n.children);
  }
  return ids;
}

/** child id -> parent node, for "Left arrow goes to parent" and expanding ancestors. */
export function parentMap(root: PlanNode): Map<number, PlanNode> {
  const parents = new Map<number, PlanNode>();
  const stack = [root];
  while (stack.length > 0) {
    const node = stack.pop()!;
    for (const child of node.children) {
      parents.set(child.id, node);
      stack.push(child);
    }
  }
  return parents;
}

export function ancestorIds(id: number, parents: Map<number, PlanNode>): number[] {
  const ids: number[] = [];
  let parent = parents.get(id);
  while (parent) {
    ids.push(parent.id);
    parent = parents.get(parent.id);
  }
  return ids;
}

export type TreeKeyResult =
  | { kind: "focus"; id: number }
  | { kind: "expand"; id: number }
  | { kind: "collapse"; id: number }
  | { kind: "none" };

/**
 * Keyboard behaviour from the WAI-ARIA "tree view" pattern:
 *   Down/Up   next/previous visible row      Home/End  first/last row
 *   Right     expand; if already open, go to the first child
 *   Left      collapse; if already closed (or a leaf), go to the parent
 */
export function treeKey(
  key: string,
  currentId: number,
  rows: VisibleRow[],
  expanded: ReadonlySet<number>,
): TreeKeyResult {
  const index = rows.findIndex((r) => r.node.id === currentId);
  if (index < 0) return { kind: "none" };
  const row = rows[index]!;
  const hasChildren = row.node.children.length > 0;

  switch (key) {
    case "ArrowDown":
      return index + 1 < rows.length ? { kind: "focus", id: rows[index + 1]!.node.id } : { kind: "none" };
    case "ArrowUp":
      return index > 0 ? { kind: "focus", id: rows[index - 1]!.node.id } : { kind: "none" };
    case "Home":
      return { kind: "focus", id: rows[0]!.node.id };
    case "End":
      return { kind: "focus", id: rows[rows.length - 1]!.node.id };
    case "ArrowRight":
      if (!hasChildren) return { kind: "none" };
      return expanded.has(currentId)
        ? { kind: "focus", id: row.node.children[0]!.id }
        : { kind: "expand", id: currentId };
    case "ArrowLeft":
      if (hasChildren && expanded.has(currentId)) return { kind: "collapse", id: currentId };
      return row.parentId !== undefined ? { kind: "focus", id: row.parentId } : { kind: "none" };
    default:
      return { kind: "none" };
  }
}
