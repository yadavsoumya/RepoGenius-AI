/**
 * Frontend API configuration helper.
 * Reads VITE_API_BASE_URL from Vite environment variables falling back to this site in a build and to local FastAPI in development.
 */

const rawBaseUrl =
  (typeof import.meta !== "undefined" &&
    import.meta.env &&
    import.meta.env.VITE_API_BASE_URL) ||
  (import.meta.env?.PROD ? "" : "http://127.0.0.1:8000");

export const API_BASE_URL = String(rawBaseUrl).replace(/\/+$/, "");

/**
 * Build a full backend API URL from a relative endpoint path.
 * @param {string} path
 * @returns {string}
 */
export function buildApiUrl(path = "") {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}
