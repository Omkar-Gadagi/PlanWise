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
    <section aria-labelledby={`${id}-title`} className="glass mx-auto max-w-md p-7 sm:mt-10">
      <h2 id={`${id}-title`} className="text-xl font-semibold tracking-tight">
        Sign in
      </h2>
      <p className="mt-1.5 text-sm text-muted">
        {notice ?? "This server needs an API key. Ask the person who runs it for one."}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <div>
          <label htmlFor={`${id}-key`} className="mb-1.5 block text-sm font-medium">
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
            className="field px-3.5 py-2.5 font-mono text-sm"
          />
          {error && (
            <p id={`${id}-error`} role="alert" className="mt-2 text-sm text-critical">
              {error}
            </p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button type="submit" disabled={!key.trim() || busy} className="btn btn-primary flex-1">
            {busy ? "Checking…" : "Sign in"}
          </button>
          {onCancel && (
            <button type="button" onClick={onCancel} className="btn py-2.5">
              Cancel
            </button>
          )}
        </div>
      </form>
      <p className="mt-5 text-xs text-muted">The key stays in this browser tab and is forgotten when you close it.</p>
    </section>
  );
}
