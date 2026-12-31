import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Moon,
  Sparkles,
  Sun,
} from "lucide-react";
import {
  clearAuthRedirectFragments,
  parseAuthRedirectState,
} from "../lib/authRedirect.js";
import {
  clearGuestSession,
  getGuestSession,
  GUEST_SESSION_EVENT,
  startGuestSession,
} from "../lib/guestSession.js";
import { isSupabaseConfigured, supabase } from "../lib/supabaseClient.js";
import { applyTheme, getActiveTheme, THEME_STORAGE_KEY } from "../lib/theme.js";
import styles from "./AuthPage.module.css";

function mapResetErrorMessage(rawMessage) {
  const lower = (rawMessage || "").toLowerCase();
  if (lower.includes("expired") || lower.includes("invalid") || lower.includes("otp")) {
    return "This password reset link is invalid or has expired. Please request a new reset email.";
  }
  if (lower.includes("different from the old password") || lower.includes("same password")) {
    return "Please choose a new password that differs from your previous password.";
  }
  if (lower.includes("rate limit")) {
    return "Too many reset requests. Please wait a minute and try again.";
  }
  return rawMessage || "Password update failed.";
}

export function AuthPage({
  redirectTo = null,
  initialMode = null,
  initialError = "",
  onRecoveryComplete = null,
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const [theme, setTheme] = useState(() => getActiveTheme());
  const [mode, setMode] = useState(() => {
    if (initialMode) return initialMode;
    const parsed = parseAuthRedirectState(location.search, window.location.hash);
    if (parsed.kind === "recovery") return "reset";
    if (parsed.kind === "error") return "forgot";
    if (parsed.kind === "mode") return parsed.mode;
    return "signin";
  });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [guestStarting, setGuestStarting] = useState(false);
  const [error, setError] = useState(() => {
    if (initialError) return initialError;
    const parsed = parseAuthRedirectState(location.search, window.location.hash);
    return parsed.kind === "error" ? parsed.message : "";
  });
  const [notice, setNotice] = useState("");
  const [resetSucceeded, setResetSucceeded] = useState(false);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        setTheme(applyTheme(saved, false));
        return;
      }
    } catch {
      // Ignore storage failures
    }
    setTheme(getActiveTheme());
  }, []);

  useEffect(() => {
    const parsed = parseAuthRedirectState(location.search, window.location.hash);
    if (parsed.kind === "error") {
      setMode("forgot");
      setError(parsed.message);
      setNotice("");
      clearAuthRedirectFragments();
      return;
    }
    if (parsed.kind === "recovery") {
      setMode("reset");
      setError("");
      setResetSucceeded(false);
    } else if (!initialMode && parsed.kind === "mode") {
      setMode(parsed.mode);
    }
  }, [location.search, location.hash, initialMode]);

  useEffect(() => {
    if (!supabase || !isSupabaseConfigured) {
      return undefined;
    }
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event) => {
      if (event === "PASSWORD_RECOVERY") {
        setMode("reset");
        setError("");
        setNotice("");
        setResetSucceeded(false);
      }
    });
    return () => {
      subscription?.unsubscribe();
    };
  }, []);

  function handleThemeSwitch(next) {
    setTheme(applyTheme(next, true));
  }

  function switchMode(nextMode) {
    setMode(nextMode);
    setError("");
    setNotice("");
    setResetSucceeded(false);
    setPassword("");
    setConfirmPassword("");
    setShowPassword(false);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setNotice("");

    if (!supabase || !isSupabaseConfigured) {
      setError(
        "Supabase authentication is not configured yet. Configure your frontend .env or use Try Without Login below."
      );
      return;
    }

    if (mode === "forgot") {
      const trimmedEmail = email.trim();
      if (!trimmedEmail) {
        setError("Please enter the email address for your account.");
        return;
      }
      setSubmitting(true);
      try {
        const redirectUrl = `${window.location.origin}/auth?recovery=1`;
        const { error: resetError } = await supabase.auth.resetPasswordForEmail(
          trimmedEmail,
          { redirectTo: redirectUrl }
        );
        if (resetError) {
          throw resetError;
        }
        setNotice(
          "If an account exists for that email, we sent a password reset link. Open the link to choose a new password."
        );
      } catch (err) {
        setError(mapResetErrorMessage(err?.message));
      } finally {
        setSubmitting(false);
      }
      return;
    }

    if (mode === "reset") {
      if (!password || password.length < 6) {
        setError("New password must be at least 6 characters.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match. Please enter the same password twice.");
        return;
      }
      setSubmitting(true);
      try {
        const { data: sessionData, error: sessionErr } =
          await supabase.auth.getSession();
        if (sessionErr || !sessionData?.session) {
          throw new Error("Recovery session missing or expired.");
        }
        const { error: updateError } = await supabase.auth.updateUser({
          password,
        });
        if (updateError) {
          throw updateError;
        }
        clearGuestSession();
        clearAuthRedirectFragments();
        setPassword("");
        setConfirmPassword("");
        setResetSucceeded(true);
        setNotice(
          "Your password has been updated successfully. You can now continue to your workspace."
        );
      } catch (err) {
        setError(mapResetErrorMessage(err?.message));
      } finally {
        setSubmitting(false);
      }
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setError("Please enter both your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "signin") {
        const { error: signInError } = await supabase.auth.signInWithPassword({
          email: trimmedEmail,
          password,
        });
        if (signInError) {
          throw signInError;
        }
        clearGuestSession();
        if (redirectTo) {
          navigate(redirectTo, { replace: true });
        }
      } else {
        const { data, error: signUpError } = await supabase.auth.signUp({
          email: trimmedEmail,
          password,
        });
        if (signUpError) {
          throw signUpError;
        }
        clearGuestSession();
        if (data?.session && redirectTo) {
          navigate(redirectTo, { replace: true });
        } else if (!data?.session) {
          setNotice(
            "Account created. Check your inbox to confirm your email address, then sign in."
          );
          setMode("signin");
        }
      }
    } catch (err) {
      setError(err?.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTryAsGuest() {
    if (guestStarting || submitting) return;
    setError("");
    setNotice("");
    setGuestStarting(true);
    try {
      await startGuestSession();
      navigate(redirectTo || "/workspace", { replace: true });
    } catch (err) {
      setError(err?.message || "Could not start guest session.");
    } finally {
      setGuestStarting(false);
    }
  }

  function handleContinueAfterReset() {
    if (typeof onRecoveryComplete === "function") {
      onRecoveryComplete();
      return;
    }
    navigate(redirectTo || "/workspace", { replace: true });
  }

  const cardTitle =
    mode === "forgot"
      ? "Reset your password"
      : mode === "reset"
        ? "Set a new password"
        : mode === "signup"
          ? "Create your account"
          : "Sign in to RepoGenius";

  const cardSubtitle =
    mode === "forgot"
      ? "Enter your account email and we will send a secure password recovery link."
      : mode === "reset"
        ? "Enter your new password below. Recovery links work once and expire shortly for security."
        : "Authenticate with Supabase Auth to upload repositories, run AI analysis, and manage isolated working snapshots.";

  return (
    <div className={styles.shell}>
      <div className={styles.topbar} role="banner">
        <div className={styles.leftGroup}>
          <Link to="/" className={styles.backLink}>
            <ArrowLeft size={14} />
            Home
          </Link>
          <span className={styles.brandText}>RepoGenius AI</span>
        </div>

        <div className={styles.themeSwitch} role="group" aria-label="Theme">
          <button
            type="button"
            aria-pressed={theme === "dark"}
            className={`${styles.themeBtn} ${
              theme === "dark" ? styles.themeBtnActive : ""
            }`}
            onClick={() => handleThemeSwitch("dark")}
          >
            <Moon size={12} />
            Dark
          </button>
          <button
            type="button"
            aria-pressed={theme === "light"}
            className={`${styles.themeBtn} ${
              theme === "light" ? styles.themeBtnActive : ""
            }`}
            onClick={() => handleThemeSwitch("light")}
          >
            <Sun size={12} />
            Light
          </button>
        </div>
      </div>

      <main className={styles.main}>
        <section className={styles.card} aria-label="Workspace authentication">
          <span className={styles.kicker}>
            <Lock size={12} />
            {mode === "forgot" || mode === "reset"
              ? "Account Recovery"
              : "Protected Workspace"}
          </span>

          <h1 className={styles.title}>{cardTitle}</h1>
          <p className={styles.subtitle}>{cardSubtitle}</p>

          {(mode === "signin" || mode === "signup") && isSupabaseConfigured && (
            <div className={styles.modeTabs} role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "signin"}
                className={`${styles.modeTab} ${
                  mode === "signin" ? styles.modeTabActive : ""
                }`}
                onClick={() => switchMode("signin")}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "signup"}
                className={`${styles.modeTab} ${
                  mode === "signup" ? styles.modeTabActive : ""
                }`}
                onClick={() => switchMode("signup")}
              >
                Sign Up
              </button>
            </div>
          )}

          {error && (
            <div className={styles.errorBox} role="alert" aria-live="polite">
              <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
              <div className={styles.messageStack}>
                <span>{error}</span>
                {mode === "reset" && (
                  <button
                    type="button"
                    className={styles.inlineLink}
                    onClick={() => switchMode("forgot")}
                  >
                    Request a new reset link
                  </button>
                )}
              </div>
            </div>
          )}

          {notice && (
            <div className={styles.noticeBox} role="status" aria-live="polite">
              <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                <CheckCircle2 size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{notice}</span>
              </div>
              {resetSucceeded && (
                <div className={styles.recoveryActions}>
                  <button
                    type="button"
                    className={styles.submitBtn}
                    onClick={handleContinueAfterReset}
                  >
                    Continue to Workspace
                  </button>
                  <button
                    type="button"
                    className={styles.inlineLink}
                    onClick={() => switchMode("signin")}
                  >
                    Back to Sign In
                  </button>
                </div>
              )}
            </div>
          )}

          {mode === "forgot" ? (
            <form className={styles.form} onSubmit={handleSubmit}>
              <div className={styles.field}>
                <label className={styles.label} htmlFor="forgot-email">
                  Email address
                </label>
                <input
                  id="forgot-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="developer@company.com"
                  className={styles.input}
                />
              </div>

              <button
                type="submit"
                className={styles.submitBtn}
                disabled={submitting || guestStarting}
              >
                {submitting ? <Loader2 size={14} /> : <Mail size={14} />}
                Send Reset Link
              </button>

              <button
                type="button"
                className={styles.inlineLink}
                onClick={() => switchMode("signin")}
              >
                Back to Sign In
              </button>
            </form>
          ) : mode === "reset" && !resetSucceeded ? (
            <form className={styles.form} onSubmit={handleSubmit}>
              <div className={styles.field}>
                <label className={styles.label} htmlFor="reset-password">
                  New password
                </label>
                <div className={styles.passwordWrap}>
                  <input
                    id="reset-password"
                    name="new-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="Minimum 6 characters"
                    className={`${styles.input} ${styles.passwordInput}`}
                  />
                  <button
                    type="button"
                    className={styles.eyeBtn}
                    aria-pressed={showPassword}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((prev) => !prev)}
                  >
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
              </div>

              <div className={styles.field}>
                <label className={styles.label} htmlFor="reset-confirm-password">
                  Confirm new password
                </label>
                <input
                  id="reset-confirm-password"
                  name="confirm-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  minLength={6}
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Re-enter your new password"
                  className={styles.input}
                />
              </div>

              <button
                type="submit"
                className={styles.submitBtn}
                disabled={submitting}
              >
                {submitting && <Loader2 size={14} />}
                Update Password
              </button>

              <button
                type="button"
                className={styles.inlineLink}
                onClick={() => switchMode("signin")}
              >
                Cancel and return to Sign In
              </button>
            </form>
          ) : mode === "signin" || mode === "signup" ? (
            <form className={styles.form} onSubmit={handleSubmit}>
              <div className={styles.field}>
                <label className={styles.label} htmlFor="auth-email">
                  Email
                </label>
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  autoComplete={mode === "signin" ? "username" : "email"}
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="developer@company.com"
                  className={styles.input}
                />
              </div>

              <div className={styles.field}>
                <label className={styles.label} htmlFor="auth-password">
                  Password
                </label>
                <div className={styles.passwordWrap}>
                  <input
                    id="auth-password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete={
                      mode === "signin" ? "current-password" : "new-password"
                    }
                    required
                    minLength={6}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="Minimum 6 characters"
                    className={`${styles.input} ${styles.passwordInput}`}
                  />
                  <button
                    type="button"
                    className={styles.eyeBtn}
                    aria-pressed={showPassword}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((prev) => !prev)}
                  >
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                {mode === "signin" && (
                  <div className={styles.forgotRow}>
                    <button
                      type="button"
                      className={styles.inlineLink}
                      onClick={() => switchMode("forgot")}
                    >
                      Forgot password?
                    </button>
                  </div>
                )}
              </div>

              <button
                type="submit"
                className={styles.submitBtn}
                disabled={submitting || guestStarting}
              >
                {submitting && <Loader2 size={14} />}
                {mode === "signin" ? "Sign In" : "Create Account"}
              </button>
            </form>
          ) : null}

          {(mode === "signin" || mode === "signup") && (
            <div className={styles.guestSection}>
              <div className={styles.divider} aria-hidden="true">
                <span>or</span>
              </div>
              <button
                type="button"
                className={styles.guestBtn}
                onClick={handleTryAsGuest}
                disabled={guestStarting || submitting}
              >
                {guestStarting ? <Loader2 size={14} /> : <Sparkles size={14} />}
                Try Without Login
              </button>
              <p className={styles.guestHint}>
                Explore limited uploads in a temporary sandbox (small
                projects of up to 200 files &amp; rate-limited AI). Sign up to save projects or use
                Organize, Reconstruct, and ZIP Export.
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}

export function AuthGate({ children }) {
  const location = useLocation();
  const [checking, setChecking] = useState(isSupabaseConfigured);
  const [session, setSession] = useState(null);
  const [guestSession, setGuestSession] = useState(() => getGuestSession());
  const [recoveryState, setRecoveryState] = useState(() => {
    const parsed = parseAuthRedirectState(
      typeof window !== "undefined" ? window.location.search : "",
      typeof window !== "undefined" ? window.location.hash : ""
    );
    if (parsed.kind === "recovery") {
      return { active: true, mode: "reset", error: "" };
    }
    if (parsed.kind === "error") {
      return { active: true, mode: "forgot", error: parsed.message };
    }
    return { active: false, mode: null, error: "" };
  });

  useEffect(() => {
    function syncGuest() {
      setGuestSession(getGuestSession());
    }
    window.addEventListener(GUEST_SESSION_EVENT, syncGuest);
    window.addEventListener("storage", syncGuest);
    return () => {
      window.removeEventListener(GUEST_SESSION_EVENT, syncGuest);
      window.removeEventListener("storage", syncGuest);
    };
  }, []);

  useEffect(() => {
    const parsed = parseAuthRedirectState(location.search, window.location.hash);
    if (parsed.kind === "recovery") {
      setRecoveryState({ active: true, mode: "reset", error: "" });
    } else if (parsed.kind === "error") {
      setRecoveryState({ active: true, mode: "forgot", error: parsed.message });
    }
  }, [location.search, location.hash]);

  useEffect(() => {
    if (!supabase || !isSupabaseConfigured) {
      setChecking(false);
      setSession(null);
      return undefined;
    }

    let active = true;
    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return;
        const nextSession = data?.session || null;
        if (nextSession) {
          clearGuestSession();
        }
        setSession(nextSession);
      })
      .finally(() => {
        if (active) setChecking(false);
      });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, nextSession) => {
      if (!active) return;
      if (event === "PASSWORD_RECOVERY") {
        setRecoveryState({ active: true, mode: "reset", error: "" });
      }
      if (nextSession && event !== "PASSWORD_RECOVERY") {
        clearGuestSession();
      }
      setSession(nextSession || null);
    });

    return () => {
      active = false;
      subscription?.unsubscribe();
    };
  }, []);

  // Without accounts there is nothing to sign in to, so visitors go straight to the demo.
  const startingGuest = useRef(false);
  const [guestError, setGuestError] = useState("");
  const startDemo = useCallback(() => {
    if (startingGuest.current) return;
    startingGuest.current = true;
    setGuestError("");
    startGuestSession()
      .catch((err) => setGuestError(err.message))
      .finally(() => {
        startingGuest.current = false;
      });
  }, []);

  useEffect(() => {
    if (!isSupabaseConfigured && !guestSession) startDemo();
  }, [guestSession, startDemo]);

  if (checking) {
    return (
      <div className={styles.centerState}>
        <Loader2 size={16} />
        <span>Checking authentication session...</span>
      </div>
    );
  }

  if (recoveryState.active) {
    return (
      <AuthPage
        initialMode={recoveryState.mode}
        initialError={recoveryState.error}
        onRecoveryComplete={() =>
          setRecoveryState({ active: false, mode: null, error: "" })
        }
      />
    );
  }

  if (session) {
    return typeof children === "function" ? children(session) : children;
  }

  if (guestSession?.guest_token) {
    return typeof children === "function"
      ? children({ user: null, isGuest: true, guest: guestSession })
      : children;
  }

  if (!isSupabaseConfigured) {
    return (
      <div className={styles.centerState} role="status">
        {guestError ? (
          <>
            <span>{guestError}</span>
            <button type="button" className={styles.guestBtn} style={{ width: "auto" }} onClick={startDemo}>
              Try again
            </button>
          </>
        ) : (
          <>
            <Loader2 size={16} />
            <span>Starting the demo...</span>
          </>
        )}
      </div>
    );
  }

  return <AuthPage />;
}

export default AuthPage;
