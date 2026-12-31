import { buildApiUrl } from "./apiConfig.js";

const GUEST_STORAGE_KEY = "repogenius-guest-session";
export const GUEST_SESSION_EVENT = "repogenius:guest-session-changed";

export const RETRY_DELAY_MS = 300;
export const MAX_RETRIES = 10;

/**
 * A guest lives on one copy of the server. A busy host may run a second copy, which answers 401
 * before doing anything, so asking again is safe and usually reaches the right copy.
 */
export async function fetchRetrying401(url, options) {
  let response = await fetch(url, options);
  for (let tries = 0; response.status === 401 && getGuestSession() && tries < MAX_RETRIES; tries += 1) {
    await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS));
    response = await fetch(url, options);
  }
  return response;
}

function notifyGuestChange() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(GUEST_SESSION_EVENT));
  }
}

export function getGuestSession() {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.sessionStorage.getItem(GUEST_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed.guest_token !== "string" || !parsed.guest_token) {
      return null;
    }
    if (parsed.expires_at) {
      const expiresMs = Date.parse(parsed.expires_at);
      if (!Number.isNaN(expiresMs) && expiresMs <= Date.now()) {
        window.sessionStorage.removeItem(GUEST_STORAGE_KEY);
        return null;
      }
    }
    return parsed;
  } catch {
    return null;
  }
}

export function setGuestSession(sessionData) {
  if (typeof window === "undefined") {
    return;
  }
  window.sessionStorage.setItem(GUEST_STORAGE_KEY, JSON.stringify(sessionData));
  notifyGuestChange();
}

export function clearGuestSession() {
  if (typeof window === "undefined") {
    return;
  }
  window.sessionStorage.removeItem(GUEST_STORAGE_KEY);
  notifyGuestChange(); // Always: an expired session is already gone from storage.
}

export function isGuestSessionActive() {
  return Boolean(getGuestSession()?.guest_token);
}

/**
 * Request an isolated, server-signed temporary guest token from the backend API.
 */
export async function startGuestSession() {
  let response;
  try {
    response = await fetch(buildApiUrl("/api/auth/guest"), {
      method: "POST",
    });
  } catch {
    throw new Error(
      "Could not reach the RepoGenius backend API to start a guest session."
    );
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok || !payload?.guest_token) {
    const msg =
      payload?.error?.message ||
      payload?.detail ||
      payload?.message ||
      `Guest login failed with status ${response.status}.`;
    throw new Error(msg);
  }

  setGuestSession(payload);
  return payload;
}

/**
 * Fetch live quota & temporary project counts for the current guest session.
 */
export async function fetchGuestStatus() {
  const guest = getGuestSession();
  if (!guest?.guest_token) {
    return null;
  }
  const response = await fetchRetrying401(buildApiUrl("/api/auth/guest/status"), {
    headers: {
      Authorization: `Bearer ${guest.guest_token}`,
    },
  });
  if (response.status === 401) {
    return null; // The session is gone. Any other failure may pass, so it returns undefined.
  }
  return response.ok ? response.json() : undefined;
}
