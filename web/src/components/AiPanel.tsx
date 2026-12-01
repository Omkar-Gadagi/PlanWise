import { SparklesIcon } from "./icons";

export function AiPanel({ summary, warning }: { summary?: string; warning?: string }) {
  if (!summary && !warning) return null;
  return (
    <section
      aria-label="AI explanation"
      className="rounded-xl border border-violet-200 bg-violet-50/60 p-4 text-sm shadow-sm"
    >
      <h2 className="mb-2 flex items-center gap-2 font-semibold text-violet-900">
        <SparklesIcon className="size-4" /> Plain-English explanation
        <span className="text-xs font-normal text-violet-700">
          (AI-written from the findings above; the findings themselves come from deterministic rules)
        </span>
      </h2>
      {summary ? (
        <div className="whitespace-pre-line leading-relaxed text-slate-800">{summary}</div>
      ) : (
        <p className="text-slate-700">{warning}</p>
      )}
    </section>
  );
}
