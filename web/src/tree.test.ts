import { describe, expect, it } from "vitest";
import { ancestorIds, indexNodes, initiallyExpanded, parentMap, treeKey, visibleRows } from "./tree";
import type { PlanNode } from "./types";

// Same idea as make_node() in the Python tests: a tiny tree with known shape.
//        1
//      /   \
//     2     4
//     |
//     3
function node(id: number, children: PlanNode[] = []): PlanNode {
  return { id, node_type: `N${id}`, startup_cost: 0, total_cost: 1, plan_rows: 1, plan_width: 4, children };
}
const root = node(1, [node(2, [node(3)]), node(4)]);
const all = new Set([1, 2, 3, 4]);

describe("visibleRows", () => {
  it("lists every node depth-first when all are expanded", () => {
    expect(visibleRows(root, all).map((r) => [r.node.id, r.depth])).toEqual([
      [1, 1],
      [2, 2],
      [3, 3],
      [4, 2],
    ]);
  });

  it("hides the children of a collapsed node", () => {
    expect(visibleRows(root, new Set([1])).map((r) => r.node.id)).toEqual([1, 2, 4]);
  });
});

describe("treeKey (WAI-ARIA tree keyboard pattern)", () => {
  const rows = visibleRows(root, all);

  it.each([
    ["ArrowDown", 1, { kind: "focus", id: 2 }],
    ["ArrowDown", 4, { kind: "none" }], // already last
    ["ArrowUp", 4, { kind: "focus", id: 3 }],
    ["Home", 3, { kind: "focus", id: 1 }],
    ["End", 1, { kind: "focus", id: 4 }],
    ["ArrowRight", 2, { kind: "focus", id: 3 }], // open: go to first child
    ["ArrowRight", 3, { kind: "none" }], // leaf
    ["ArrowLeft", 2, { kind: "collapse", id: 2 }], // open: collapse
    ["ArrowLeft", 3, { kind: "focus", id: 2 }], // leaf: go to parent
    ["ArrowLeft", 1, { kind: "collapse", id: 1 }],
    ["x", 1, { kind: "none" }],
  ] as const)("%s on node %i", (key, current, expected) => {
    expect(treeKey(key, current, rows, all)).toEqual(expected);
  });

  it("expands a collapsed node on ArrowRight", () => {
    const collapsed = new Set([1]);
    expect(treeKey("ArrowRight", 2, visibleRows(root, collapsed), collapsed)).toEqual({
      kind: "expand",
      id: 2,
    });
  });

  it("goes to the parent on ArrowLeft when already collapsed", () => {
    const collapsed = new Set([1]);
    expect(treeKey("ArrowLeft", 2, visibleRows(root, collapsed), collapsed)).toEqual({
      kind: "focus",
      id: 1,
    });
  });
});

describe("big plans", () => {
  it("opens small plans fully and big ones only at the top", () => {
    expect(initiallyExpanded(root).sort()).toEqual([1, 2, 3, 4]);
    let id = 1;
    const wide = node(id++, Array.from({ length: 50 }, () => node(id++, [node(id++), node(id++)])));
    expect(visibleRows(wide, new Set(initiallyExpanded(wide))).length).toBe(151);
    const bigger = node(0, [wide, node(999)]);
    expect(visibleRows(bigger, new Set(initiallyExpanded(bigger))).length).toBe(53);
  });

  it("indexes 5,000 nodes quickly", () => {
    let deep = node(5000);
    for (let i = 4999; i > 0; i--) deep = node(i, [deep]);
    const started = performance.now();
    expect(indexNodes(deep).size).toBe(5000);
    expect(performance.now() - started).toBeLessThan(100);
  });
});

describe("ancestorIds", () => {
  it("walks up to the root", () => {
    expect(ancestorIds(3, parentMap(root))).toEqual([2, 1]);
    expect(ancestorIds(1, parentMap(root))).toEqual([]);
  });
});
