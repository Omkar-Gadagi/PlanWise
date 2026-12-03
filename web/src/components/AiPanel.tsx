import { SparklesIcon } from "./icons";

export function AiPanel({ summary, warning }: { summary?: string; warning?: string }) {
  if (!summary && !warning) return null;
  return (
    <section aria-label="AI explanation" className="glass px-6 py-5 text-sm">
      <h2 className="flex items-center gap-2 font-semibold">
        <SparklesIcon className="size-4 text-accent" /> In plain English
      </h2>
      {summary ? (
        <>
          <div className="mt-2 max-w-prose leading-relaxed whitespace-pre-line">{summary}</div>
          <p className="mt-3 text-xs text-muted">
            Written by AI from the findings below. The findings themselves come from fixed rules.
          </p>
        </>
      ) : (
        <p className="mt-2 text-muted">{warning}</p>
      )}
    </section>
  );
}
