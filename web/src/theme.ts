import { useState } from "react";

type Theme = "light" | "dark";
const KEY = "theme";

/** Light unless this person chose dark in this browser. */
function saved(): Theme {
  return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
}

export function applyTheme(theme = saved()) {
  document.documentElement.dataset.theme = theme;
}

export function useTheme() {
  const [theme, setTheme] = useState(saved);
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    localStorage.setItem(KEY, next);
    applyTheme(next);
    setTheme(next);
  };
  return { theme, toggle };
}
