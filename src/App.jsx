import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { parseAuthRedirectState } from "./lib/authRedirect.js";
import { clearGuestSession } from "./lib/guestSession.js";
import { isSupabaseConfigured, supabase } from "./lib/supabaseClient.js";
import AuthPage, { AuthGate } from "./pages/AuthPage.jsx";
import ExamplePage from "./pages/ExamplePage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import WorkspacePage from "./pages/WorkspacePage.jsx";

function AuthRedirectCoordinator() {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (location.pathname.startsWith("/auth")) {
      return;
    }
    const parsed = parseAuthRedirectState(location.search, window.location.hash);
    if (parsed.kind === "recovery" || parsed.kind === "error") {
      navigate(`/auth${location.search}${window.location.hash}`, { replace: true });
    }
  }, [location.pathname, location.search, location.hash, navigate]);

  useEffect(() => {
    if (!supabase || !isSupabaseConfigured) {
      return undefined;
    }
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event) => {
      if (event === "PASSWORD_RECOVERY" && !window.location.pathname.startsWith("/auth")) {
        navigate("/auth?recovery=1", { replace: true });
      }
      if (event === "SIGNED_IN") {
        clearGuestSession();
      }
    });
    return () => {
      subscription?.unsubscribe();
    };
  }, [navigate]);

  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthRedirectCoordinator />
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/example" element={<ExamplePage />} />
        <Route
          path="/auth"
          element={
            isSupabaseConfigured ? (
              <AuthPage redirectTo="/workspace" />
            ) : (
              <Navigate to="/workspace" replace />
            )
          }
        />
        <Route
          path="/workspace"
          element={
            <AuthGate>
              {(session) => <WorkspacePage session={session} />}
            </AuthGate>
          }
        />
        <Route
          path="/workspace/:projectId"
          element={
            <AuthGate>
              {(session) => <WorkspacePage session={session} />}
            </AuthGate>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
