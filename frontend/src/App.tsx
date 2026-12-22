import { useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useAuth } from "./hooks/useAuth";
import { ThemeProvider } from "./context/ThemeContext";
import { SignInPromptProvider } from "./components/SignInPrompt";
import Login from "./pages/Login";
import EmailVerify from "./pages/EmailVerify";
import Landing from "./pages/Landing";
import TabsLibrary from "./pages/TabsLibrary";
import TabViewer from "./pages/TabViewer";
import Account from "./pages/Account";
import Callback from "./pages/Callback";
import { EIGHTBITIFY_URL } from "./lib/eightbitify";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

/** Only `/account` needs a session; everything else works for guests. */
function RequireAuth({ children }: { children: React.ReactNode }) {
  const { isLoading, user } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-base" role="status" aria-label="Loading">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-accent border-t-transparent" />
      </div>
    );
  }

  if (!user) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }

  return <>{children}</>;
}

/** Old 16-bit links. nginx.conf redirects full page loads; this covers in-app navigation. */
function GoTo8bitify() {
  useEffect(() => {
    window.location.replace(EIGHTBITIFY_URL);
  }, []);
  return null;
}

export default function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <SignInPromptProvider>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/auth/email" element={<EmailVerify />} />
              <Route path="/callback" element={<Callback />} />
              <Route path="/" element={<Landing />} />
              <Route path="/tabs" element={<TabsLibrary />} />
              <Route path="/tab/:jobId" element={<TabViewer />} />
              <Route path="/16bit/*" element={<GoTo8bitify />} />
              <Route path="/chiptune/*" element={<GoTo8bitify />} />
              <Route
                path="/account"
                element={
                  <RequireAuth>
                    <Account />
                  </RequireAuth>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </SignInPromptProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
