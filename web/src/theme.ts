// Dark (the default) or light. public/theme.js sets it before the page is drawn.

import { useState } from "react";

export type Theme = "light" | "dark";
const STORAGE_KEY = "planwise.theme";

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.dataset.theme === "light" ? "light" : "dark",
  );

  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Storage blocked: the choice lasts until the page is reloaded.
    }
    document.documentElement.dataset.theme = next;
    setTheme(next);
  }

  return [theme, toggle];
}
