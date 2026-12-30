/**
 * Parse Supabase Auth redirect hash/query parameters for password recovery and expired-link errors.
 */
export function parseAuthRedirectState(
  search = typeof window !== "undefined" ? window.location.search : "",
  hash = typeof window !== "undefined" ? window.location.hash : ""
) {
  const searchParams = new URLSearchParams(search || "");
  const cleanHash = (hash || "").replace(/^#/, "");
  const hashParams = new URLSearchParams(cleanHash);

  const errorCode =
    hashParams.get("error_code") || searchParams.get("error_code") || "";
  const errorName = hashParams.get("error") || searchParams.get("error") || "";
  const errorDesc =
    hashParams.get("error_description") ||
    searchParams.get("error_description") ||
    "";

  if (errorCode || errorName) {
    const normalized = `${errorCode} ${errorName} ${errorDesc}`.toLowerCase();
    if (
      normalized.includes("otp_expired") ||
      normalized.includes("expired") ||
      normalized.includes("access_denied") ||
      normalized.includes("invalid")
    ) {
      return {
        kind: "error",
        code: errorCode || errorName,
        message:
          "This password reset link is invalid or has expired. Please request a new reset email.",
      };
    }
    return {
      kind: "error",
      code: errorCode || errorName,
      message: errorDesc || "Authentication link could not be verified.",
    };
  }

  const recoveryType = hashParams.get("type") || searchParams.get("type") || "";
  const hasRecoveryFlag = searchParams.get("recovery") === "1";
  const hasAccessToken = Boolean(hashParams.get("access_token"));

  if (recoveryType === "recovery" || (hasRecoveryFlag && hasAccessToken)) {
    return {
      kind: "recovery",
      code: "recovery",
      message: "",
    };
  }

  const requestedMode = searchParams.get("mode");
  if (requestedMode === "signup" || requestedMode === "forgot" || requestedMode === "signin") {
    return {
      kind: "mode",
      mode: requestedMode,
      message: "",
    };
  }

  return { kind: "none", code: "", message: "" };
}

export function clearAuthRedirectFragments() {
  if (typeof window === "undefined") {
    return;
  }
  const url = new URL(window.location.href);
  let changed = false;
  if (url.hash) {
    url.hash = "";
    changed = true;
  }
  for (const param of [
    "error",
    "error_code",
    "error_description",
    "type",
    "code",
    "recovery",
  ]) {
    if (url.searchParams.has(param)) {
      url.searchParams.delete(param);
      changed = true;
    }
  }
  if (changed) {
    const nextSearch = url.searchParams.toString();
    const cleanPath = `${url.pathname}${nextSearch ? `?${nextSearch}` : ""}`;
    window.history.replaceState({}, document.title, cleanPath);
  }
}
