import { createClient } from "@supabase/supabase-js";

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
 * Retrieve the active Supabase JWT access token for backend API requests.
 */
export async function getAccessToken() {
  if (!supabase) {
    return null;
  }
  const { data, error } = await supabase.auth.getSession();
  if (error) {
    throw new Error(error.message || "Failed to retrieve auth session.");
  }
  return data?.session?.access_token || null;
}

/**
 * Return an Authorization header object for authenticated backend calls.
 */
export async function requireAuthHeader() {
  if (!supabase) {
    throw new Error(
      "Supabase authentication is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in your frontend .env file."
    );
  }
  const token = await getAccessToken();
  if (!token) {
    throw new Error("Authentication required. Please sign in to continue.");
  }
  return {
    Authorization: `Bearer ${token}`,
  };
}
