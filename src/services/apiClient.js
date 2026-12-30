import { buildApiUrl } from "../lib/apiConfig.js";
import { fetchRetrying401 } from "../lib/guestSession.js";
import { requireAuthHeader } from "../lib/supabaseClient.js";

export function extractErrorMessage(payload, fallback) {
  if (payload && typeof payload === "object") {
    if (payload.error && typeof payload.error.message === "string") {
      return payload.error.message;
    }
    if (typeof payload.detail === "string") {
      return payload.detail;
    }
    if (typeof payload.message === "string") {
      return payload.message;
    }
  }
  return fallback;
}

export async function parseJsonResponse(response, fallbackMessage) {
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const err = new Error(extractErrorMessage(payload, fallbackMessage));
    err.status = response.status;
    throw err;
  }
  return payload;
}

export async function authorizedFetch(path, options = {}) {
  const authHeaders = await requireAuthHeader();
  const mergedHeaders = {
    ...authHeaders,
    ...(options.headers || {}),
  };
  return fetchRetrying401(buildApiUrl(path), {
    ...options,
    headers: mergedHeaders,
  });
}

export async function authorizedJson(path, fallbackMessage, options = {}) {
  const response = await authorizedFetch(path, options);
  return parseJsonResponse(response, fallbackMessage);
}
