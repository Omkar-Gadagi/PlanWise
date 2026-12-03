// @vitest-environment jsdom
// Component tests: the whole App against a fake API. They click and type like a user and look
// things up by label and role, so they also check that the UI is accessible.

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { setApiKey } from "./session";

const PERMISSIONS: Record<string, string[]> = {
  viewer: ["plan:analyze"],
  analyst: ["ai:use", "plan:analyze", "sql:explain"],
  operator: ["ai:use", "metrics:read", "plan:analyze", "sql:execute", "sql:explain"],
};

const ANALYSIS = {
  summary: {
    analyzed: false,
    generic_plan: false,
    total_cost: 1,
    node_count: 1,
    finding_counts: { critical: 0, warning: 0, info: 0 },
  },
  tree: { id: 1, node_type: "Result", startup_cost: 0, total_cost: 1, plan_rows: 1, plan_width: 4, children: [] },
  findings: [],
};

let requests: { path: string; auth: string | null; body: unknown }[];
let validKeys: Record<string, string>; // key -> role
let authRequired: boolean;
let analysis: object;
let hold: Promise<void> | null; // lets a test decide when an analysis answers

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

beforeEach(() => {
  requests = [];
  validKeys = { "pw_a": "analyst", "pw_v": "viewer", "pw_o": "operator" };
  authRequired = true;
  analysis = ANALYSIS;
  hold = null;
  document.documentElement.dataset.theme = "light";
  localStorage.clear();
  setApiKey(null);
  Element.prototype.scrollIntoView = () => {}; // jsdom has no layout
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const auth = new Headers(init?.headers).get("Authorization");
    requests.push({ path, auth, body: init?.body ? JSON.parse(init.body as string) : null });
    if (path === "/health") return json(200, { ok: true, database: "connected", version: "1", ai: "gemini" });
    const role = auth ? validKeys[auth.replace("Bearer ", "")] : authRequired ? null : "operator";
    if (role === undefined) return json(401, { detail: "invalid or expired API key", code: "unauthenticated" });
    if (path === "/api/v1/session") {
      return json(200, {
        auth_required: authRequired,
        authenticated: auth !== null,
        name: role ? `${role}-user` : "anonymous",
        role,
        permissions: role ? PERMISSIONS[role] : [],
      });
    }
    await hold;
    if (init?.signal?.aborted) throw new DOMException("aborted", "AbortError");
    return json(200, analysis);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function signIn(key: string) {
  const user = userEvent.setup();
  render(<App />);
  await user.type(await screen.findByLabelText("API key"), key);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  return user;
}

it("shows no sign-in at all when the server runs without keys", async () => {
  authRequired = false;
  render(<App />);

  expect(await screen.findByRole("tab", { name: "Run SQL" })).toBeTruthy();
  expect(screen.queryByLabelText("API key")).toBeNull();
  expect(screen.queryByRole("button", { name: /sign/i })).toBeNull();
});

it("reports a wrong key and does not keep it", async () => {
  await signIn("pw_wrong");

  expect((await screen.findByRole("alert")).textContent).toContain("invalid or expired");
  expect(sessionStorage.length).toBe(0);
});

it("signs in, sends the key with requests, and signs out", async () => {
  const user = await signIn("pw_a");
  await user.click(await screen.findByRole("tab", { name: "Run SQL" }));
  await user.type(screen.getByLabelText(/SQL query/), "SELECT 1");
  await user.click(screen.getByRole("button", { name: /Explain query/ }));

  expect((await screen.findAllByText("No problems found")).length).toBeGreaterThan(0);
  const explain = requests.find((r) => r.path === "/api/v1/explain")!;
  expect(explain.auth).toBe("Bearer pw_a");

  await user.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("API key")).toBeTruthy();
  expect(screen.queryByText("No problems found")).toBeNull(); // results are cleared too
  expect(sessionStorage.length).toBe(0);
});

it("an analyst can plan queries but not run them", async () => {
  const user = await signIn("pw_a");
  await user.click(await screen.findByRole("tab", { name: "Run SQL" }));
  // This example asks for ANALYZE, which the role does not allow.
  await user.click(screen.getByRole("button", { name: "Large seq scan" }));

  const run = screen.getByLabelText<HTMLInputElement>(/Run the query/);
  expect(run.disabled).toBe(true);
  expect(run.checked).toBe(false);
  await user.click(screen.getByRole("button", { name: /Explain query/ }));
  expect(requests.find((r) => r.path === "/api/v1/explain")!.body).toMatchObject({ analyze: false });
});

it("a viewer is told why Run SQL is unavailable, and gets no AI toggle", async () => {
  const user = await signIn("pw_v");
  await user.click(await screen.findByRole("tab", { name: "Run SQL" }));

  expect(screen.getByText(/not allowed to run SQL/)).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: /Explain query/ }).disabled).toBe(true);
  expect(screen.queryByLabelText(/plain English/)).toBeNull();
});

it("asks to sign in again when the key stops working", async () => {
  const user = await signIn("pw_o");
  await user.click(await screen.findByRole("tab", { name: "Paste a plan" }));
  await user.click(screen.getByRole("button", { name: "Healthy index scan" }));
  validKeys = {}; // the administrator removed the key
  await user.click(screen.getByRole("button", { name: /Analyze plan/ }));

  expect(await screen.findByText(/no longer works/)).toBeTruthy();
  expect(sessionStorage.length).toBe(0);

  validKeys = { pw_new: "operator" };
  await user.type(screen.getByLabelText("API key"), "pw_new");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  const plan = await screen.findByLabelText<HTMLTextAreaElement>(/^Plan \(/);
  expect(plan.value).toContain("Index Scan"); // the typed plan survived
});

// ------------------------------------------------------------- without authentication

async function open() {
  authRequired = false;
  const user = userEvent.setup();
  render(<App />);
  await user.type(await screen.findByLabelText(/SQL query/), "SELECT 1");
  return user;
}
const submit = () => screen.getByRole<HTMLButtonElement>("button", { name: /Explain query/ });
const explains = () => requests.filter((r) => r.path === "/api/v1/explain");

it("starts on Run SQL when there is a database", async () => {
  await open();
  expect(screen.getByRole("tab", { name: "Run SQL" }).getAttribute("aria-selected")).toBe("true");
});

it("does not run with a settings line it cannot read", async () => {
  const user = await open();
  const settings = screen.getByLabelText(/Planner settings/);
  await user.type(settings, "work_mem 64kB");

  expect(screen.getByText("work_mem 64kB", { selector: "code" })).toBeTruthy();
  expect(submit().disabled).toBe(true);

  await user.clear(settings);
  await user.type(settings, "work_mem = 64kB");
  await user.click(submit());
  expect(explains()[0]!.body).toMatchObject({ settings: { work_mem: "64kB" } });
});

it("an edited example is no longer that example", async () => {
  const user = await open();
  const button = screen.getByRole("button", { name: "Large seq scan" });
  await user.click(button);
  expect(button.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText(/Expected: SEQ_SCAN_LARGE/)).toBeTruthy();

  await user.type(screen.getByLabelText(/SQL query/), " AND 1=1");
  expect(button.getAttribute("aria-pressed")).toBe("false");
  expect(screen.queryByText(/Expected:/)).toBeNull();
});

it("never asks to run a query with placeholders", async () => {
  const user = await open();
  await user.type(screen.getByLabelText(/SQL query/), " WHERE a = $1");
  expect(screen.getByLabelText<HTMLInputElement>(/Run the query/).disabled).toBe(true);
  await user.click(submit());
  expect(explains()[0]!.body).toMatchObject({ analyze: false });
});

it("can cancel a running analysis", async () => {
  const user = await open();
  let release = () => {};
  hold = new Promise((resolve) => (release = resolve));
  await user.click(submit());
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  release();
  await new Promise((resolve) => setTimeout(resolve, 20));

  expect(screen.queryByRole("tree")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(submit().disabled).toBe(false);
});

it("compares with a baseline until told to stop", async () => {
  const user = await open();
  const measured = (ms: number, findings: object[]) => ({
    ...ANALYSIS,
    summary: { ...ANALYSIS.summary, analyzed: true, execution_time_ms: ms },
    findings,
  });
  const scan = { rule_id: "SEQ_SCAN_LARGE", severity: "critical", node_id: 1, title: "Large scan", message: "m", suggestion: "s" };
  analysis = measured(500, [scan]);
  await user.click(submit());
  await user.click(await screen.findByRole("button", { name: "Compare with next run" }));
  analysis = measured(5, []);
  await user.click(submit());

  const card = await screen.findByRole("region", { name: "Comparison with the baseline" });
  expect(card.textContent).toContain("100× faster");
  expect(card.textContent).toContain("FixedLarge scan");
  await user.click(screen.getByRole("button", { name: "Stop comparing" }));
  expect(screen.queryByRole("region", { name: "Comparison with the baseline" })).toBeNull();
});

it("copies a report", async () => {
  const user = await open(); // userEvent provides a clipboard to read back
  await user.click(submit());
  await user.click(await screen.findByRole("button", { name: "Copy report" }));
  const copied = await navigator.clipboard.readText();
  expect(copied).toContain("# PlanWise report");
  expect(copied).toContain("SELECT 1");
});

it("remembers the chosen theme", async () => {
  const user = await open();
  await user.click(screen.getByRole("button", { name: "Switch to dark theme" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("planwise.theme")).toBe("dark");
  expect(screen.getByRole("button", { name: "Switch to light theme" })).toBeTruthy();
});

it("a result that arrives after signing out is thrown away", async () => {
  const user = await signIn("pw_o");
  await user.type(await screen.findByLabelText(/SQL query/), "SELECT secret FROM t");
  let release = () => {};
  hold = new Promise((resolve) => (release = resolve));
  await user.click(submit());
  await user.click(screen.getByRole("button", { name: "Sign out" }));
  release();
  await screen.findByLabelText("API key");
  await new Promise((resolve) => setTimeout(resolve, 20));

  expect(screen.queryByRole("tree", { hidden: true })).toBeNull();
  expect(document.body.textContent).not.toContain("secret");
});

// ------------------------------------------------------------- search and filters

async function openPlan() {
  const user = await open();
  const leaf = (id: number, table: string, extra = {}) => ({
    ...ANALYSIS.tree,
    id,
    node_type: "Seq Scan",
    relation_name: table,
    ...extra,
  });
  const finding = (node_id: number, severity: string, title: string) => ({
    rule_id: "R",
    severity,
    node_id,
    title,
    message: "m",
    suggestion: "s",
  });
  analysis = {
    ...ANALYSIS,
    summary: { ...ANALYSIS.summary, analyzed: true, execution_time_ms: 10, finding_counts: { critical: 1, warning: 0, info: 1 } },
    tree: { ...ANALYSIS.tree, node_type: "Hash Join", children: [leaf(2, "orders", { self_time_pct: 80 }), leaf(3, "customers")] },
    findings: [finding(2, "critical", "Large scan"), finding(3, "info", "Heap fetches")],
  };
  await user.click(submit());
  await screen.findByRole("tree");
  return user;
}
const rows = () => screen.queryAllByRole("treeitem").map((el) => /#(\d+)/.exec(el.textContent!)![1]);

it("searches the plan and keeps one row reachable with Tab", async () => {
  const user = await openPlan();
  expect(rows()).toEqual(["1", "2", "3"]);
  const search = screen.getByRole("searchbox", { name: "Search the plan" });

  await user.type(search, "customers");
  expect(rows()).toEqual(["1", "3"]); // the match and the way to it
  expect(screen.getByText("1 of 3 nodes match")).toBeTruthy();
  // Node 2 was selected and is now hidden.
  expect(screen.getAllByRole("treeitem").filter((el) => el.tabIndex === 0)).toHaveLength(1);

  await user.keyboard("{Escape}");
  expect(rows()).toEqual(["1", "2", "3"]);
  await user.type(search, "zzz");
  expect(rows()).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Show all nodes" }));
  expect(rows()).toEqual(["1", "2", "3"]);
});

it("filters slow nodes, and Show node gets past the filter", async () => {
  const user = await openPlan();
  await user.click(screen.getByRole("button", { name: "Slow" }));
  expect(rows()).toEqual(["1", "2"]);

  await user.click(screen.getByRole("button", { name: /Show node #3/ }));
  expect(rows()).toEqual(["1", "2", "3"]);
  expect(screen.getByRole("treeitem", { selected: true }).textContent).toContain("#3");
});

it("moves through a filtered tree with the keyboard", async () => {
  const user = await openPlan();
  await user.type(screen.getByRole("searchbox", { name: "Search the plan" }), "customers");
  screen.getAllByRole("treeitem")[0]!.focus();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement!.textContent).toContain("#3");
  await user.keyboard("{ArrowLeft}");
  expect(document.activeElement!.textContent).toContain("#1");
  await user.keyboard("{ArrowLeft}{Enter}"); // nothing closes while filtering
  expect(rows()).toEqual(["1", "3"]);
});

it("searches and filters findings", async () => {
  const user = await openPlan();
  const titles = () => screen.queryAllByRole("heading", { level: 3, name: /Large scan|Heap fetches/ }).map((h) => h.textContent);
  expect(titles()).toEqual(["Large scan", "Heap fetches"]);

  await user.click(screen.getByRole("button", { name: "Info 1" }));
  expect(titles()).toEqual(["Heap fetches"]);
  await user.type(screen.getByRole("searchbox", { name: "Search findings" }), "orders");
  expect(titles()).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Show all findings" }));
  expect(titles()).toEqual(["Large scan", "Heap fetches"]);
});
