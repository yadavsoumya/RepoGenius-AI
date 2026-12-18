import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Loader2,
  Lock,
  Moon,
  Sun,
} from "lucide-react";
import { isSupabaseConfigured, supabase } from "../lib/supabaseClient.js";
import { applyTheme, getActiveTheme, THEME_STORAGE_KEY } from "../lib/theme.js";
import styles from "./AuthPage.module.css";

export function AuthPage({ redirectTo = null }) {
  const navigate = useNavigate();
  const [theme, setTheme] = useState(() => getActiveTheme());
  const [mode, setMode] = useState("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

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

  function handleThemeSwitch(next) {
    setTheme(applyTheme(next, true));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setNotice("");

    if (!supabase || !isSupabaseConfigured) {
      setError(
        "Supabase authentication is not configured yet. Add VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to your frontend .env file."
      );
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
            Protected Workspace
          </span>

          <h1 className={styles.title}>
            {mode === "signin" ? "Sign in to RepoGenius" : "Create your account"}
          </h1>
          <p className={styles.subtitle}>
            Authenticate with Supabase Auth to upload repositories, run AI
            analysis, and manage isolated working snapshots.
          </p>

          {!isSupabaseConfigured ? (
            <div className={styles.noticeBox} role="status">
              <strong>Supabase configuration required</strong>
              <span>
                Frontend authentication cannot connect until you configure a
                real Supabase project in your frontend <code>.env</code> file:
              </span>
              <pre className={styles.codeList}>
{`VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://your-project.supabase.co
VITE_SUPABASE_ANON_KEY=your-supabase-anon-key`}
              </pre>
              <span>
                See <code>DEPLOYMENT.md</code> for database schema and Storage
                bucket setup instructions.
              </span>
            </div>
          ) : (
            <>
              <div className={styles.modeTabs} role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === "signin"}
                  className={`${styles.modeTab} ${
                    mode === "signin" ? styles.modeTabActive : ""
                  }`}
                  onClick={() => {
                    setMode("signin");
                    setError("");
                    setNotice("");
                  }}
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
                  onClick={() => {
                    setMode("signup");
                    setError("");
                    setNotice("");
                  }}
                >
                  Sign Up
                </button>
              </div>

              {error && (
                <div className={styles.errorBox} role="alert">
                  <AlertCircle size={15} />
                  <span>{error}</span>
                </div>
              )}

              {notice && (
                <div className={styles.noticeBox} role="status">
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <CheckCircle2 size={15} />
                    <span>{notice}</span>
                  </div>
                </div>
              )}

              <form className={styles.form} onSubmit={handleSubmit}>
                <label className={styles.field}>
                  <span className={styles.label}>Email</span>
                  <input
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="developer@company.com"
                    className={styles.input}
                  />
                </label>

                <label className={styles.field}>
                  <span className={styles.label}>Password</span>
                  <input
                    type="password"
                    autoComplete={
                      mode === "signin" ? "current-password" : "new-password"
                    }
                    required
                    minLength={6}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder="Minimum 6 characters"
                    className={styles.input}
                  />
                </label>

                <button
                  type="submit"
                  className={styles.submitBtn}
                  disabled={submitting}
                >
                  {submitting && <Loader2 size={14} />}
                  {mode === "signin" ? "Sign In" : "Create Account"}
                </button>
              </form>
            </>
          )}
        </section>
      </main>
    </div>
  );
}

export function AuthGate({ children }) {
  const [checking, setChecking] = useState(isSupabaseConfigured);
  const [session, setSession] = useState(null);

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
        setSession(data?.session || null);
      })
      .finally(() => {
        if (active) setChecking(false);
      });

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      if (!active) return;
      setSession(nextSession || null);
    });

    return () => {
      active = false;
      subscription?.unsubscribe();
    };
  }, []);

  if (checking) {
    return (
      <div className={styles.centerState}>
        <Loader2 size={16} />
        <span>Checking authentication session...</span>
      </div>
    );
  }

  if (!session) {
    return <AuthPage />;
  }

  return typeof children === "function" ? children(session) : children;
}

export default AuthPage;
