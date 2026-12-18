import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import AuthPage, { AuthGate } from "./pages/AuthPage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import WorkspacePage from "./pages/WorkspacePage.jsx";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/auth" element={<AuthPage redirectTo="/workspace" />} />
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
