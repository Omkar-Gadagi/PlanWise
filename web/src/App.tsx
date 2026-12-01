import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { Header } from "./components/Header";
import { InputPanel } from "./components/InputPanel";
import { Results } from "./components/Results";
import type { ExplainRequest, Health, PlanAnalysis } from "./types";

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [analysis, setAnalysis] = useState<PlanAnalysis | null>(null);
  const [runId, setRunId] = useState(0); // new id per result: resets tree state
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const resultsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealthError(true));
  }, []);

  async function run(call: () => Promise<PlanAnalysis>) {
    setLoading(true);
    setError(null);
    setAnnouncement("Analyzing…");
    try {
      const result = await call();
      setAnalysis(result);
      setRunId((n) => n + 1);
      const c = result.summary.finding_counts;
      setAnnouncement(
        `Analysis complete: ${c.critical} critical, ${c.warning} warnings, ${c.info} info.`,
      );
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (e) {
      const apiError = e instanceof ApiError ? e : new ApiError(String(e), 0);
      setError(apiError);
      setAnalysis(null); // don't leave old results under an error: they'd look like this query's
      setAnnouncement(`Error: ${apiError.message}`);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <a
        href="#results"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-10 focus:rounded focus:bg-white focus:px-3 focus:py-2"
      >
        Skip to results
      </a>
      <Header health={health} healthError={healthError} />
      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6">
        <InputPanel
          health={health}
          loading={loading}
          onExplain={(req: ExplainRequest) => run(() => api.explain(req))}
          onAnalyzePlan={(planText, ai) => run(() => api.analyzePlan(planText, ai))}
        />

        {/* Screen readers hear the outcome of each run without moving focus. */}
        <p className="sr-only" aria-live="polite" role="status">
          {announcement}
        </p>

        {error && (
          <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
            <p className="font-semibold">
              {error.status === 0 ? "Connection problem" : `Request failed (HTTP ${error.status})`}
              {error.code && <span className="ml-2 font-mono text-xs font-normal text-red-700">{error.code}</span>}
            </p>
            <p className="mt-1">{error.message}</p>
          </div>
        )}

        <div id="results" ref={resultsRef} tabIndex={-1} className="scroll-mt-4 outline-none">
          {analysis ? (
            <Results key={runId} analysis={analysis} />
          ) : (
            !error && (
              <p className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
                Pick an example above, or paste your own plan / query, to see where the time goes and
                what to fix.
              </p>
            )
          )}
        </div>
      </main>
      <footer className="mx-auto max-w-7xl px-4 pb-8 text-xs text-slate-400 sm:px-6">
        Findings come from deterministic rules. SQL runs read-only, in a transaction that is always rolled back.
      </footer>
    </>
  );
}
