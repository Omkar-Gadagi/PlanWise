import { useId, useState, type FormEvent } from "react";
import { ApiError } from "../api";

interface Props {
  /** Resolves when the key works, rejects with an ApiError when it does not. */
  onSignIn: (key: string) => Promise<void>;
  onCancel?: () => void;
  notice?: string;
}

export function SignIn({ onSignIn, onCancel, notice }: Props) {
  const id = useId();
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!key.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSignIn(key.trim());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Sign-in failed.");
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby={`${id}-title`}
      className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
    >
      <h2 id={`${id}-title`} className="text-lg font-semibold">
        Sign in
      </h2>
      <p className="mt-1 text-sm text-slate-600">
        {notice ?? "This server needs an API key. Ask the person who runs it for one."}
      </p>
      <form onSubmit={submit} className="mt-4 space-y-3">
        <label htmlFor={`${id}-key`} className="block text-sm font-medium">
          API key
        </label>
        <input
          id={`${id}-key`}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={key}
          onChange={(e) => setKey(e.target.value)}
          aria-invalid={error !== null}
          aria-describedby={error ? `${id}-error` : undefined}
          placeholder="pw_…"
          className="w-full rounded-lg border border-slate-300 p-2.5 font-mono text-sm focus:border-teal-600"
        />
        {error && (
          <p id={`${id}-error`} role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={!key.trim() || busy}
            className="rounded-lg bg-teal-700 px-5 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {busy ? "Checking…" : "Sign in"}
          </button>
          {onCancel && (
            <button type="button" onClick={onCancel} className="text-sm font-medium text-slate-600 hover:text-slate-900">
              Cancel
            </button>
          )}
        </div>
      </form>
      <p className="mt-4 text-xs text-slate-500">The key stays in this browser tab and is forgotten when you close it.</p>
    </section>
  );
}
