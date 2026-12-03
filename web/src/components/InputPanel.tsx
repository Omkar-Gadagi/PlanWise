import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { EXAMPLES, parseSettings, settingsToText, type Example } from "../examples";
import type { ExplainRequest, Health, Permission } from "../types";

export type Mode = "sql" | "plan";

interface Props {
  health: Health | null;
  /** What the signed-in user may do. Only hides controls: the server enforces it. */
  permissions: Permission[];
  loading: boolean;
  onExplain: (request: ExplainRequest, label: string) => void;
  onAnalyzePlan: (planText: string, ai: boolean, label: string) => void;
  onCancel: () => void;
}

const TABS: { id: Mode; label: string }[] = [
  { id: "sql", label: "Run SQL" },
  { id: "plan", label: "Paste a plan" },
];

export function InputPanel({ health, permissions, loading, onExplain, onAnalyzePlan, onCancel }: Props) {
  const [chosenMode, setMode] = useState<Mode | null>(null);
  const [sql, setSql] = useState("");
  const [analyze, setAnalyze] = useState(true);
  const [buffers, setBuffers] = useState(true);
  const [settingsText, setSettingsText] = useState("");
  const [planText, setPlanText] = useState("");
  const [ai, setAi] = useState(false);
  const [example, setExample] = useState<Example | null>(null);
  const tabRefs = useRef<Record<Mode, HTMLButtonElement | null>>({ sql: null, plan: null });
  const ids = useId();

  const mayExecute = permissions.includes("sql:execute");
  const dbReady = health?.database === "connected" && permissions.includes("sql:explain");
  // Start on the tab that works here, until the user picks one.
  const mode: Mode = chosenMode ?? (dbReady ? "sql" : "plan");
  const aiEnabled = !!health && health.ai !== "none";
  const aiAvailable = aiEnabled && permissions.includes("ai:use");
  const hasPlaceholders = /\$\d+/.test(sql);
  const willExecute = analyze && mayExecute && !hasPlaceholders;
  const settings = parseSettings(settingsText);
  const canSubmit =
    !loading &&
    (mode === "sql" ? dbReady && sql.trim() !== "" && settings.invalid.length === 0 : planText.trim() !== "");

  function submit() {
    if (!canSubmit) return;
    if (mode === "sql") {
      const label = example?.label ?? sql.trim().replace(/\s+/g, " ").slice(0, 80);
      onExplain({ sql, analyze: willExecute, buffers, ai: ai && aiAvailable, settings: settings.settings }, label);
    } else {
      onAnalyzePlan(planText, ai && aiAvailable, example?.label ?? "Pasted plan");
    }
  }

  function loadExample(next: Example) {
    setExample(next);
    setSql(next.sql);
    setAnalyze(next.analyze);
    setSettingsText(settingsToText(next.settings));
    if (next.plan) setPlanText(JSON.stringify(next.plan, null, 2));
  }

  /** Typing makes it the user's own query: the example's "Expected" no longer applies. */
  function edited<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value);
      setExample(null);
    };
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
    <section aria-label="Input" className="glass p-4 sm:p-6">
      <div role="tablist" aria-label="Input mode" className="inline-flex rounded-2xl border border-line bg-field p-1">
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
              className={`rounded-xl px-4 py-2 text-sm font-medium transition-colors ${
                selected ? "bg-fill text-fill-fg" : "text-muted hover:text-fg"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div id={`${ids}-panel`} role="tabpanel" aria-labelledby={`${ids}-tab-${mode}`}>
      <form
        className="mt-5 space-y-5"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        {mode === "sql" ? (
          <>
            {health && !dbReady && (
              <p className="rounded-xl border border-line bg-raised px-4 py-3 text-sm">
                {health.database === "connected"
                  ? "Your API key is not allowed to run SQL: that needs the analyst role. You can still paste a plan."
                  : health.database === "not_configured"
                    ? "This server has no database, so SQL cannot be run. Use “Paste a plan” instead."
                    : "The database is not reachable right now. You can still paste a plan."}
              </p>
            )}
            <div>
              <label htmlFor={`${ids}-sql`} className="mb-1.5 block text-sm font-medium">
                SQL query <span className="font-normal text-muted">(one read-only SELECT)</span>
              </label>
              <textarea
                id={`${ids}-sql`}
                value={sql}
                onChange={(e) => edited(setSql)(e.target.value)}
                onKeyDown={onTextareaKey}
                rows={6}
                wrap="off"
                maxLength={20_480}
                spellCheck={false}
                placeholder="SELECT * FROM orders WHERE customer_id = 4242"
                className="field scroll block max-h-[60dvh] p-4 font-mono text-sm leading-relaxed"
              />
            </div>
          </>
        ) : (
          <div>
            <label htmlFor={`${ids}-plan`} className="mb-1.5 block text-sm font-medium">
              Plan <span className="font-normal text-muted">(no database needed)</span>
            </label>
            <textarea
              id={`${ids}-plan`}
              value={planText}
              onChange={(e) => edited(setPlanText)(e.target.value)}
              onKeyDown={onTextareaKey}
              rows={9}
              wrap="off"
              spellCheck={false}
              placeholder='[{"Plan": {"Node Type": "Seq Scan", ...}}]'
              aria-describedby={`${ids}-plan-hint`}
              className="field scroll block max-h-[60dvh] p-4 font-mono text-xs leading-relaxed"
            />
            <p id={`${ids}-plan-hint`} className="mt-1.5 text-xs text-muted">
              Paste the output of <code className="font-mono">EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)</code> and your
              query. Copied straight from psql is fine.
            </p>
          </div>
        )}

        <fieldset>
          <legend className="mb-2 text-sm font-medium">Try an example</legend>
          <div className="flex flex-wrap gap-2">
            {examples.map((ex) => (
              <button
                key={ex.name}
                type="button"
                onClick={() => loadExample(ex)}
                aria-pressed={example?.name === ex.name}
                className="btn rounded-full aria-pressed:border-accent aria-pressed:bg-accent/15"
              >
                {ex.label}
              </button>
            ))}
          </div>
          {/* Visible text instead of a title tooltip: a tooltip would become the button's
              accessible name, and touch/keyboard users could not read it at all. */}
          <div aria-live="polite">
            {example && (
              <p className="mt-3 max-w-prose text-sm leading-relaxed text-muted">
                {example.description}{" "}
                <span className="text-fg">
                  Expected: {example.expects.length ? example.expects.join(", ") : "no findings"}.
                </span>
              </p>
            )}
          </div>
        </fieldset>

        {mode === "sql" && (
          <div className="grid gap-5 border-t border-line pt-5 md:grid-cols-2">
            <div className="space-y-3">
              <Toggle
                checked={willExecute}
                onChange={setAnalyze}
                disabled={!mayExecute || hasPlaceholders}
                label="Run the query"
                hint={
                  hasPlaceholders
                    ? "Not possible with $1 placeholders. PlanWise uses a generic plan with estimates."
                    : mayExecute
                      ? "For real row counts and timings. Read-only, rolled back, time-limited."
                      : "Needs the operator role. Without it, PlanWise uses the planner's estimates."
                }
              />
              {willExecute && <Toggle checked={buffers} onChange={setBuffers} label="Count blocks read (I/O)" />}
            </div>
            <div>
              <label htmlFor={`${ids}-settings`} className="mb-1.5 block text-sm font-medium">
                Planner settings <span className="font-normal text-muted">(optional)</span>
              </label>
              <textarea
                id={`${ids}-settings`}
                value={settingsText}
                onChange={(e) => edited(setSettingsText)(e.target.value)}
                onKeyDown={onTextareaKey}
                rows={2}
                spellCheck={false}
                placeholder="work_mem = 64kB"
                aria-invalid={settings.invalid.length > 0}
                aria-describedby={`${ids}-settings-hint`}
                className="field block px-3.5 py-2.5 font-mono text-xs leading-relaxed"
              />
              <p id={`${ids}-settings-hint`} aria-live="polite" className="mt-1.5 text-xs text-muted">
                {settings.invalid.length > 0 ? (
                  <span className="text-critical">
                    Write it as “name = value”: <code className="font-mono">{settings.invalid[0]}</code>
                  </span>
                ) : (
                  "One “name = value” per line, for this query only."
                )}
              </p>
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5">
          {aiAvailable ? (
            <Toggle checked={ai} onChange={setAi} label="Explain in plain English (AI)" />
          ) : (
            <span className="text-xs text-muted">{aiEnabled ? "AI explanations need the analyst role." : ""}</span>
          )}
          <div className="flex w-full items-center gap-2 sm:w-auto">
            {loading && (
              <button type="button" onClick={onCancel} className="btn py-2.5">
                Cancel
              </button>
            )}
            <button
              type="submit"
              disabled={!canSubmit}
              aria-busy={loading}
              aria-keyshortcuts="Control+Enter"
              title="Ctrl + Enter"
              className="btn btn-primary flex-1 sm:min-w-40"
            >
              {loading ? "Analyzing…" : mode === "sql" ? "Explain query" : "Analyze plan"}
            </button>
          </div>
        </div>
      </form>
      </div>
    </section>
  );
}

function Toggle(props: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex items-start gap-3">
      {/* A real checkbox, drawn as a switch: keyboard and screen readers work by themselves. */}
      <input
        id={id}
        type="checkbox"
        checked={props.checked}
        disabled={props.disabled}
        onChange={(e) => props.onChange(e.target.checked)}
        aria-describedby={props.hint ? `${id}-hint` : undefined}
        className="relative mt-0.5 h-5 w-9 shrink-0 cursor-pointer appearance-none rounded-full border border-muted/60 bg-field transition-colors before:absolute before:top-[3px] before:left-[3px] before:size-3 before:rounded-full before:bg-muted before:transition-transform checked:border-fill checked:bg-fill checked:before:translate-x-4 checked:before:bg-fill-fg disabled:cursor-not-allowed disabled:opacity-50"
      />
      <div className="min-w-0">
        <label htmlFor={id} className="text-sm font-medium">
          {props.label}
        </label>
        {props.hint && (
          <p id={`${id}-hint`} className="text-xs leading-relaxed text-muted">
            {props.hint}
          </p>
        )}
      </div>
    </div>
  );
}
