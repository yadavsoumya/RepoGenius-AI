/**
 * Shared Dark / Light theme state synced via <meta name="color-scheme"> and localStorage.
 */

export const THEME_STORAGE_KEY = "repogenius-color-scheme";

export function getActiveTheme() {
  if (typeof document === "undefined") return "dark";
  const meta = document.querySelector('meta[name="color-scheme"]');
  return meta && meta.content === "light" ? "light" : "dark";
}

export function applyTheme(theme, persist = false) {
  if (typeof document === "undefined") return "dark";
  const next = theme === "light" ? "light" : "dark";
  const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]');
  const themeColorMeta = document.querySelector('meta[name="theme-color"]');

  if (colorSchemeMeta) colorSchemeMeta.content = next;
  if (themeColorMeta) themeColorMeta.content = next === "light" ? "#f6f4ef" : "#090909";

  if (persist) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Ignore storage quota or restricted context errors
    }
  }
  return next;
}
