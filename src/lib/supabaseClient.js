import { createClient } from "@supabase/supabase-js";
import { clearGuestSession, getGuestSession } from "./guestSession.js";

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL || "").trim();
const supabaseAnonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY || "").trim();

function isValidHttpUrl(value) {
  if (!value) {
    return false;
  }
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export const isSupabaseConfigured = Boolean(
  isValidHttpUrl(supabaseUrl) && supabaseAnonKey.length > 0
);

export const supabase = isSupabaseConfigured
  ? createClient(supabaseUrl, supabaseAnonKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    })
  : null;

/**
 * Retrieve the active Supabase JWT (preferred) or temporary guest JWT for backend API calls.
 */
export async function getAccessToken() {
  if (supabase) {
    const { data, error } = await supabase.auth.getSession();
    if (error) {
      throw new Error(error.message || "Failed to retrieve auth session.");
    }
    if (data?.session?.access_token) {
      clearGuestSession();
      return data.session.access_token;
    }
  }

  const guestSession = getGuestSession();
  return guestSession?.guest_token || null;
}

/**
 * Return an Authorization header object for authenticated or temporary guest backend calls.
 */
export async function requireAuthHeader() {
  const token = await getAccessToken();
  if (!token) {
    if (!supabase) {
      throw new Error(
        "No active guest session found. Click 'Try Without Login' or configure Supabase Auth."
      );
    }
    throw new Error("Authentication required. Please sign in or try guest mode to continue.");
  }
  return {
    Authorization: `Bearer ${token}`,
  };
}
