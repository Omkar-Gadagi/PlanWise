import type { Severity } from "../types";
import { CriticalIcon, InfoIcon, WarningIcon } from "./icons";

// Severity is never shown by colour alone: every badge has an icon AND a text label
// (WCAG 1.4.1 "Use of Color").
export const SEVERITY_STYLE: Record<
  Severity,
  { label: string; Icon: typeof CriticalIcon; text: string; tint: string; bar: string }
> = {
  critical: {
    label: "Critical",
    Icon: CriticalIcon,
    text: "text-critical",
    tint: "border-critical/30 bg-critical/8",
    bar: "bg-critical",
  },
  warning: {
    label: "Warning",
    Icon: WarningIcon,
    text: "text-warning",
    tint: "border-warning/30 bg-warning/8",
    bar: "bg-warning",
  },
  info: {
    label: "Info",
    Icon: InfoIcon,
    text: "text-info",
    tint: "border-info/30 bg-info/8",
    bar: "bg-info",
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
  const { label, Icon, text, tint } = SEVERITY_STYLE[severity];
  // "2 critical", "1 warning" / "2 warnings", "3 info": only "warning" takes a plural.
  const plural = severity === "warning" && count !== 1 ? "s" : "";
  const fullText = count === undefined ? label : `${count} ${label.toLowerCase()}${plural}`;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${text} ${tint}`}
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
