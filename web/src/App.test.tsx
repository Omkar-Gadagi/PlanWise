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

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

beforeEach(() => {
  requests = [];
  validKeys = { "pw_a": "analyst", "pw_v": "viewer", "pw_o": "operator" };
  authRequired = true;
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
    return json(200, ANALYSIS);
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
  await user.click(await screen.findByRole("button", { name: "Healthy index scan" }));
  validKeys = {}; // the administrator removed the key
  await user.click(screen.getByRole("button", { name: /Analyze plan/ }));

  expect(await screen.findByText(/no longer works/)).toBeTruthy();
  expect(sessionStorage.length).toBe(0);

  validKeys = { pw_new: "operator" };
  await user.type(screen.getByLabelText("API key"), "pw_new");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  const plan = await screen.findByLabelText<HTMLTextAreaElement>(/Plan JSON/);
  expect(plan.value).toContain("Index Scan"); // the typed plan survived
});
