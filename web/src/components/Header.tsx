import { useTheme } from "../theme";
import type { Health, Session } from "../types";
import { MoonIcon, SunIcon } from "./icons";

interface Props {
  health: Health | null;
  healthError: boolean;
  session: Session | null;
  onSignIn: () => void;
  onSignOut: () => void;
}

export function Header({ health, healthError, session, onSignIn, onSignOut }: Props) {
  const [theme, toggleTheme] = useTheme();
  const database = databaseStatus(health, healthError);
  return (
    <header className="sticky top-0 z-20 px-3 pt-3 sm:px-6">
      <div className="glass glass-header mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <img src="/favicon.svg" alt="" className="size-8" />
          <h1 className="text-[0.95rem] font-semibold tracking-tight">PlanWise</h1>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
          <ul className="flex items-center gap-4 text-muted" aria-label="Server status">
            <li>
              <Status {...database} />
            </li>
            {health && health.ai !== "none" && (
              <li>
                <Status tone="ok" text={health.ai === "gemini" ? "Gemini" : "AI on"} />
              </li>
            )}
          </ul>
          {session?.authenticated && (
            <span className="text-muted">
              <span className="font-medium text-fg">{session.name}</span> ({session.role})
            </span>
          )}
          {session?.authenticated && (
            <button type="button" onClick={onSignOut} className="btn">
              Sign out
            </button>
          )}
          {/* With no permissions at all, the sign-in form is already on screen. */}
          {session?.auth_required && !session.authenticated && session.permissions.length > 0 && (
            <button type="button" onClick={onSignIn} className="btn">
              Use an API key
            </button>
          )}
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            className="btn size-9 p-0"
          >
            {theme === "dark" ? <SunIcon className="size-4" /> : <MoonIcon className="size-4" />}
          </button>
        </div>
      </div>
    </header>
  );
}

type Tone = "ok" | "idle" | "bad";

function databaseStatus(health: Health | null, healthError: boolean): { text: string; tone: Tone } {
  if (healthError) return { text: "API unreachable", tone: "bad" };
  if (!health) return { text: "Checking…", tone: "idle" };
  switch (health.database) {
    case "connected":
      return { text: "Database connected", tone: "ok" };
    case "not_configured":
      return { text: "No database", tone: "idle" };
    default:
      return { text: "Database unreachable", tone: "bad" };
  }
}

const DOT: Record<Tone, string> = { ok: "bg-accent", idle: "bg-muted/60", bad: "bg-critical" };

function Status({ text, tone }: { text: string; tone: Tone }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden="true" className={`size-2 rounded-full ${DOT[tone]}`} />
      {text}
    </span>
  );
}
