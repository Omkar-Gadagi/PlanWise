import type { ReactNode } from "react";
import type { Health } from "../types";
import { DatabaseIcon, SparklesIcon } from "./icons";

interface Props {
  health: Health | null;
  healthError: boolean;
}

export function Header({ health, healthError }: Props) {
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <div
            aria-hidden="true"
            className="grid size-9 place-items-center rounded-lg bg-teal-700 font-mono text-lg font-bold text-white"
          >
            P
          </div>
          <div>
            <h1 className="text-lg font-semibold leading-tight">PlanWise</h1>
            <p className="text-xs text-slate-500">Why is this PostgreSQL query slow, and how do I fix it?</p>
          </div>
        </div>
        <ul className="flex flex-wrap items-center gap-2 text-xs" aria-label="Server status">
          <li>
            <StatusChip
              icon={<DatabaseIcon className="size-3.5" />}
              {...databaseStatus(health, healthError)}
            />
          </li>
          {health && (
            <li>
              <StatusChip
                icon={<SparklesIcon className="size-3.5" />}
                text={health.ai === "none" ? "AI off" : `AI: ${health.ai === "gemini" ? "Gemini" : "OpenAI-compatible"}`}
                tone={health.ai === "none" ? "muted" : "ok"}
              />
            </li>
          )}
          {health && <li className="text-slate-400">v{health.version}</li>}
        </ul>
      </div>
    </header>
  );
}

function databaseStatus(health: Health | null, healthError: boolean) {
  if (healthError) return { text: "API unreachable", tone: "bad" as const };
  if (!health) return { text: "Checking…", tone: "muted" as const };
  switch (health.database) {
    case "connected":
      return { text: "Database connected", tone: "ok" as const };
    case "not_configured":
      return { text: "No database (paste mode only)", tone: "muted" as const };
    default:
      return { text: "Database unreachable", tone: "bad" as const };
  }
}

const TONES = {
  ok: "bg-teal-50 text-teal-800 ring-teal-200",
  muted: "bg-slate-100 text-slate-600 ring-slate-200",
  bad: "bg-red-50 text-red-800 ring-red-200",
};

function StatusChip({ icon, text, tone }: { icon: ReactNode; text: string; tone: keyof typeof TONES }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 ring-inset ${TONES[tone]}`}>
      {icon}
      {text}
    </span>
  );
}
