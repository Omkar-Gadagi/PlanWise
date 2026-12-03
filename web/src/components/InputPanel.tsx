import { useId, useRef, useState, type KeyboardEvent } from "react";
import { EXAMPLES, settingsToText, textToSettings, type Example } from "../examples";
import type { ExplainRequest, Health, Permission } from "../types";

export type Mode = "sql" | "plan";

interface Props {
  health: Health | null;
  /** What the signed-in user may do. Only hides controls: the server enforces it. */
  permissions: Permission[];
  loading: boolean;
  onExplain: (request: ExplainRequest) => void;
  onAnalyzePlan: (planText: string, ai: boolean) => void;
}

const TABS: { id: Mode; label: string }[] = [
  { id: "sql", label: "Run SQL" },
  { id: "plan", label: "Paste plan JSON" },
];

export function InputPanel({ health, permissions, loading, onExplain, onAnalyzePlan }: Props) {
  const [mode, setMode] = useState<Mode>("plan");
  const [sql, setSql] = useState("");
  const [analyze, setAnalyze] = useState(false);
  const [buffers, setBuffers] = useState(true);
  const [settingsText, setSettingsText] = useState("");
  const [planText, setPlanText] = useState("");
  const [ai, setAi] = useState(false);
  const [example, setExample] = useState<Example | null>(null);
  const tabRefs = useRef<Record<Mode, HTMLButtonElement | null>>({ sql: null, plan: null });
  const ids = useId();

  const mayExplain = permissions.includes("sql:explain");
  const mayExecute = permissions.includes("sql:execute");
  const dbReady = health?.database === "connected" && mayExplain;
  const aiEnabled = !!health && health.ai !== "none";
  const aiAvailable = aiEnabled && permissions.includes("ai:use");
  const willExecute = analyze && mayExecute;
  const hasPlaceholders = /\$\d+/.test(sql);
  const canSubmit = !loading && (mode === "sql" ? dbReady && sql.trim() !== "" : planText.trim() !== "");

  function submit() {
    if (!canSubmit) return;
    if (mode === "sql") {
      onExplain({ sql, analyze: willExecute, buffers, ai: ai && aiAvailable, settings: textToSettings(settingsText) });
    } else {
      onAnalyzePlan(planText, ai && aiAvailable);
    }
  }

  function loadExample(example: Example) {
    setExample(example);
    setSql(example.sql);
    setAnalyze(example.analyze);
    setSettingsText(settingsToText(example.settings));
    if (example.plan) setPlanText(JSON.stringify(example.plan, null, 2));
  }

  // Ctrl+Enter / Cmd+Enter submits from any text box.
  function onTextareaKey(event: KeyboardEvent) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  }

  // Tabs pattern: Left/Right arrows move between tabs (WAI-ARIA "tabs").
  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next: Mode = mode === "sql" ? "plan" : "sql";
    setMode(next);
    tabRefs.current[next]?.focus();
  }

  const examples = mode === "plan" ? EXAMPLES.filter((e) => e.plan) : EXAMPLES;

  return (
    <section aria-label="Input" className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div role="tablist" aria-label="Input mode" className="flex border-b border-slate-200 px-2">
        {TABS.map((tab) => {
          const selected = mode === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el;
              }}
              id={`${ids}-tab-${tab.id}`}
              role="tab"
              type="button"
              aria-selected={selected}
              aria-controls={`${ids}-panel`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setMode(tab.id)}
              onKeyDown={onTabKey}
              className={`-mb-px border-b-2 px-4 py-3 text-sm font-medium ${
                selected
                  ? "border-teal-700 text-teal-800"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <form
        id={`${ids}-panel`}
        role="tabpanel"
        aria-labelledby={`${ids}-tab-${mode}`}
        className="space-y-4 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <fieldset>
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Load an example{mode === "plan" ? " (real plans captured from the demo database)" : ""}
          </legend>
          <div className="flex flex-wrap gap-2">
            {examples.map((ex) => (
              <button
                key={ex.name}
                type="button"
                onClick={() => loadExample(ex)}
                aria-pressed={example?.name === ex.name}
                className="rounded-full border border-slate-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:border-teal-600 hover:bg-teal-50 hover:text-teal-800 aria-pressed:border-teal-700 aria-pressed:bg-teal-700 aria-pressed:text-white"
              >
                {ex.label}
              </button>
            ))}
          </div>
          {/* Visible text instead of a title tooltip: a tooltip would become the button's
              accessible name, and touch/keyboard users could not read it at all. */}
          {example && (
            <p aria-live="polite" className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs leading-relaxed text-slate-600">
              {example.description}{" "}
              <span className="font-medium text-slate-800">
                Expected: {example.expects.length ? example.expects.join(", ") : "no findings"}.
              </span>
            </p>
          )}
        </fieldset>

        {mode === "sql" ? (
          <>
            {!dbReady && (
              <p className="rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-700">
                {health?.database === "connected"
                  ? "Your API key is not allowed to run SQL: that needs the analyst role. You can still paste a plan JSON."
                  : health?.database === "not_configured"
                  ? "No database is configured on this server, so SQL cannot be run. Use “Paste plan JSON” instead."
                  : "The database is not reachable right now. You can still paste a plan JSON."}
              </p>
            )}
            <div>
              <label htmlFor={`${ids}-sql`} className="mb-1 block text-sm font-medium">
                SQL query <span className="font-normal text-slate-500">(one read-only SELECT)</span>
              </label>
              <textarea
                id={`${ids}-sql`}
                value={sql}
                onChange={(e) => setSql(e.target.value)}
                onKeyDown={onTextareaKey}
                rows={6}
                spellCheck={false}
                placeholder="SELECT * FROM orders WHERE customer_id = 4242"
                className="w-full rounded-lg border border-slate-300 p-3 font-mono text-sm focus:border-teal-600"
              />
              {hasPlaceholders && (
                <p className="mt-1 text-xs text-slate-600">
                  This query has $n placeholders, so PlanWise plans it with GENERIC_PLAN. That
                  cannot be combined with “Run the query”.
                </p>
              )}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Toggle
                  checked={willExecute}
                  onChange={setAnalyze}
                  disabled={!mayExecute}
                  label="Run the query (EXPLAIN ANALYZE)"
                  hint={
                    mayExecute
                      ? "Executes it for real row counts and timings: read-only, rolled back, time-limited."
                      : "Needs the operator role. Without it, PlanWise uses the planner's estimates."
                  }
                />
                <Toggle
                  checked={buffers}
                  onChange={setBuffers}
                  disabled={!willExecute}
                  label="Include I/O counters (BUFFERS)"
                />
              </div>
              <div>
                <label htmlFor={`${ids}-settings`} className="mb-1 block text-sm font-medium">
                  Planner settings <span className="font-normal text-slate-500">(optional)</span>
                </label>
                <textarea
                  id={`${ids}-settings`}
                  value={settingsText}
                  onChange={(e) => setSettingsText(e.target.value)}
                  onKeyDown={onTextareaKey}
                  rows={2}
                  spellCheck={false}
                  placeholder="work_mem = 64kB"
                  aria-describedby={`${ids}-settings-hint`}
                  className="w-full rounded-lg border border-slate-300 p-2 font-mono text-xs focus:border-teal-600"
                />
                <p id={`${ids}-settings-hint`} className="text-xs text-slate-500">
                  One “name = value” per line, applied to this query only (SET LOCAL).
                </p>
              </div>
            </div>
          </>
        ) : (
          <div>
            <label htmlFor={`${ids}-plan`} className="mb-1 block text-sm font-medium">
              Plan JSON{" "}
              <span className="font-normal text-slate-500">
                (output of EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) …; no database needed)
              </span>
            </label>
            <textarea
              id={`${ids}-plan`}
              value={planText}
              onChange={(e) => setPlanText(e.target.value)}
              onKeyDown={onTextareaKey}
              rows={10}
              spellCheck={false}
              placeholder='[{"Plan": {"Node Type": "Seq Scan", ...}}]'
              className="w-full rounded-lg border border-slate-300 p-3 font-mono text-xs focus:border-teal-600"
            />
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
          {aiAvailable ? (
            <Toggle checked={ai} onChange={setAi} label="Explain in plain English (AI)" />
          ) : (
            <span className="text-xs text-slate-500">
              {aiEnabled ? "AI explanations need the analyst role." : "AI explanations are off on this server."}
            </span>
          )}
          <button
            type="submit"
            disabled={!canSubmit}
            aria-busy={loading}
            className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-teal-800 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {loading ? "Analyzing…" : mode === "sql" ? "Explain query" : "Analyze plan"}
            <kbd className="hidden rounded bg-teal-900 px-1.5 font-sans text-[10px] sm:inline">Ctrl ↵</kbd>
          </button>
        </div>
      </form>
    </section>
  );
}

function Toggle(props: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className={props.disabled ? "opacity-50" : undefined}>
      <label htmlFor={id} className="flex cursor-pointer items-center gap-2 text-sm font-medium">
        <input
          id={id}
          type="checkbox"
          checked={props.checked}
          disabled={props.disabled}
          onChange={(e) => props.onChange(e.target.checked)}
          aria-describedby={props.hint ? `${id}-hint` : undefined}
          className="size-4 accent-teal-700"
        />
        {props.label}
      </label>
      {props.hint && (
        <p id={`${id}-hint`} className="ml-6 text-xs text-slate-500">
          {props.hint}
        </p>
      )}
    </div>
  );
}
