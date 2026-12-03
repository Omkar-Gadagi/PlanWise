import { useEffect, useState } from "react";
import { CheckIcon, CopyIcon } from "./icons";

interface Props {
  /** A function when building the text is work: it then only runs on click. */
  text: string | (() => string);
  label?: string;
}

export function CopyButton({ text, label = "Copy SQL" }: Props) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(typeof text === "string" ? text : text());
      setState("copied");
    } catch {
      setState("failed"); // e.g. clipboard blocked on a non-HTTPS origin
    }
  }

  return (
    <button type="button" onClick={copy} className="btn shrink-0">
      {state === "copied" ? <CheckIcon className="size-3.5 text-accent" /> : <CopyIcon className="size-3.5" />}
      {/* aria-live so screen readers hear "Copied" after pressing the button */}
      <span aria-live="polite">
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label}
      </span>
    </button>
  );
}
