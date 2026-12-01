import type { Severity } from "../types";
import { CriticalIcon, InfoIcon, WarningIcon } from "./icons";

// Severity is never shown by colour alone: every badge has an icon AND a text label
// (WCAG 1.4.1 "Use of Color").
export const SEVERITY_STYLE: Record<
  Severity,
  { label: string; Icon: typeof CriticalIcon; badge: string; text: string; border: string }
> = {
  critical: {
    label: "Critical",
    Icon: CriticalIcon,
    badge: "bg-red-50 text-red-800 ring-red-200",
    text: "text-red-700",
    border: "border-l-red-600",
  },
  warning: {
    label: "Warning",
    Icon: WarningIcon,
    badge: "bg-amber-50 text-amber-900 ring-amber-200",
    text: "text-amber-700",
    border: "border-l-amber-500",
  },
  info: {
    label: "Info",
    Icon: InfoIcon,
    badge: "bg-sky-50 text-sky-900 ring-sky-200",
    text: "text-sky-700",
    border: "border-l-sky-500",
  },
};

export const SEVERITIES: Severity[] = ["critical", "warning", "info"];

interface Props {
  severity: Severity;
  count?: number;
  /** compact: icon + number only visually; the full label stays for screen readers. */
  compact?: boolean;
}

export function SeverityBadge({ severity, count, compact = false }: Props) {
  const { label, Icon, badge } = SEVERITY_STYLE[severity];
  // "2 critical", "1 warning" / "2 warnings", "3 info": only "warning" takes a plural.
  const plural = severity === "warning" && count !== 1 ? "s" : "";
  const fullText = count === undefined ? label : `${count} ${label.toLowerCase()}${plural}`;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset ${badge}`}
      title={compact ? fullText : undefined}
    >
      <Icon className="size-3.5 shrink-0" />
      {compact ? (
        <>
          <span aria-hidden="true">{count}</span>
          <span className="sr-only">{fullText}</span>
        </>
      ) : (
        <span>{fullText}</span>
      )}
    </span>
  );
}
