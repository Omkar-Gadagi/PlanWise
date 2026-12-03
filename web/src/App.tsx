import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { Header } from "./components/Header";
import { InputPanel } from "./components/InputPanel";
import { Results, type Run } from "./components/Results";
import { SignIn } from "./components/SignIn";
import { getApiKey, setApiKey } from "./session";
import type { Health, PlanAnalysis, Session } from "./types";

const HEALTH_INTERVAL_MS = 30_000;

export function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const [showSignIn, setShowSignIn] = useState(false);
  const [signInNotice, setSignInNotice] = useState<string>();
  const [current, setCurrent] = useState<Run | null>(null);
  const [baseline, setBaseline] = useState<Run | null>(null);
  const [panelId, setPanelId] = useState(0); // new id on sign-out: forgets the typed query
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const resultsRef = useRef<HTMLDivElement>(null);
  const request = useRef<AbortController | null>(null);
  const nextRunId = useRef(1);

  /** The stored key no longer works (expired or removed): back to "not signed in". */
  const dropKey = useCallback(async () => {
    setApiKey(null);
    setSession(await api.session());
    setSignInNotice("Your API key no longer works. Sign in again; what you typed is still there.");
    setShowSignIn(true);
  }, []);

  const loadSession = useCallback(async () => {
    try {
      setSession(await api.session());
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && getApiKey()) await dropKey();
      else throw e;
    }
  }, [dropKey]);

  // The database can go away and come back while the page is open, so keep checking.
  const hasSession = session !== null;
  useEffect(() => {
    let stopped = false;
    async function check() {
      try {
        const next = await api.health();
        if (stopped) return;
        setHealth(next);
        if (!hasSession) await loadSession();
        if (!stopped) setHealthError(false);
      } catch {
        if (!stopped) setHealthError(true);
      }
    }
    void check();
    const timer = setInterval(() => {
      if (!document.hidden) void check();
    }, HEALTH_INTERVAL_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [hasSession, loadSession]);

  async function signIn(key: string) {
    const previous = getApiKey();
    setApiKey(key);
    try {
      setSession(await api.session());
    } catch (e) {
      setApiKey(previous);
      throw e;
    }
    setShowSignIn(false);
    setSignInNotice(undefined);
    setError(null);
    setAnnouncement("Signed in.");
  }

  async function signOut() {
    // The next person at this screen must not see anything of this session, including the
    // answer to a request that is still on its way.
    request.current?.abort();
    request.current = null;
    setLoading(false);
    setApiKey(null);
    setCurrent(null);
    setBaseline(null);
    setPanelId((n) => n + 1);
    setError(null);
    setShowSignIn(false);
    setSignInNotice(undefined);
    setAnnouncement("Signed out.");
    setSession(await api.session().catch(() => null));
  }

  function cancel() {
    request.current?.abort();
    request.current = null;
    setLoading(false);
    setAnnouncement("Cancelled.");
  }

  async function run(
    about: { label: string; sql?: string },
    call: (signal: AbortSignal) => Promise<PlanAnalysis>,
  ) {
    const controller = new AbortController();
    request.current?.abort();
    request.current = controller;
    setLoading(true);
    setError(null);
    setAnnouncement("Analyzing…");
    try {
      const analysis = await call(controller.signal);
      if (controller.signal.aborted) return;
      setCurrent({ ...about, id: nextRunId.current++, analysis });
      const c = analysis.summary.finding_counts;
      setAnnouncement(`Analysis complete: ${c.critical} critical, ${c.warning} warnings, ${c.info} info.`);
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (e) {
      if (controller.signal.aborted) return;
      const apiError = e instanceof ApiError ? e : new ApiError(String(e), 0);
      setError(apiError);
      setCurrent(null); // don't leave old results under an error: they'd look like this query's
      setAnnouncement(`Error: ${apiError.message}`);
      if (apiError.status === 401 && getApiKey()) await dropKey().catch(() => setHealthError(true));
    } finally {
      if (request.current === controller) setLoading(false);
    }
  }

  const permissions = session?.permissions ?? [];
  const mustSignIn = session !== null && permissions.length === 0;
  const signingIn = mustSignIn || showSignIn;

  return (
    <>
      <a href="#results" className="btn sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-30">
        Skip to results
      </a>
      <Header
        health={health}
        healthError={healthError}
        session={session}
        onSignIn={() => setShowSignIn(true)}
        onSignOut={signOut}
      />
      <main className="mx-auto max-w-7xl space-y-8 px-3 py-8 sm:px-6 sm:py-10">
        {signingIn ? (
          <SignIn
            onSignIn={signIn}
            notice={signInNotice}
            onCancel={mustSignIn ? undefined : () => setShowSignIn(false)}
          />
        ) : (
          <div className="px-1">
            <p className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">Why is this query slow?</p>
            <p className="mt-2 max-w-prose text-muted">
              PlanWise reads the PostgreSQL plan, finds the problems and suggests the fix.
            </p>
          </div>
        )}
        {/* Hidden rather than removed, so a query typed before the key expired survives. */}
        <div hidden={signingIn}>
          <InputPanel
            key={panelId}
            health={health}
            permissions={permissions}
            loading={loading}
            onExplain={(body, label) => run({ label, sql: body.sql }, (signal) => api.explain(body, signal))}
            onAnalyzePlan={(text, ai, label) => run({ label }, (signal) => api.analyzePlan(text, ai, signal))}
            onCancel={cancel}
          />
        </div>

        {/* Screen readers hear the outcome of each run without moving focus. */}
        <p className="sr-only" aria-live="polite" role="status" data-testid="announcement">
          {announcement}
        </p>

        {error && (
          <div role="alert" className="glass border-critical/40 px-6 py-5 text-sm">
            <p className="font-semibold text-critical">
              {error.status === 0 ? "Connection problem" : "That did not work"}
            </p>
            <p className="mt-1.5 max-w-prose leading-relaxed">{error.message}</p>
            {error.code && <p className="mt-2 font-mono text-xs text-muted">{error.code}</p>}
          </div>
        )}

        <div id="results" ref={resultsRef} tabIndex={-1} className="scroll-mt-28 outline-none">
          {current && !signingIn && (
            <Results key={current.id} run={current} baseline={baseline} onBaseline={setBaseline} />
          )}
        </div>
      </main>
      <footer className="mx-auto max-w-7xl px-4 pb-10 text-xs text-muted sm:px-7">
        Findings come from fixed rules, not from AI. SQL runs read-only and is always rolled back.
        {health && ` Version ${health.version}.`}
      </footer>
    </>
  );
}
