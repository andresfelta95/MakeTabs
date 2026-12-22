import { lazy, Suspense, useEffect, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionProvider, ThemeProvider, ToastProvider } from "pixelkit";
import { useAuth } from "./hooks/useAuth";
import { SettingsProvider, useSettings } from "./context/Settings";
import AppLinks from "./components/AppLinks";
import Broken from "./components/Broken";
import { LoadingPage } from "./components/Layout";
import { SignInPromptProvider } from "./components/SignInPrompt";
import Landing from "./pages/Landing";
import { EIGHTBITIFY_URL } from "./lib/eightbitify";

const TabsLibrary = lazy(() => import("./pages/TabsLibrary"));
const TabViewer = lazy(() => import("./pages/TabViewer"));
const Login = lazy(() => import("./pages/Login"));
const EmailVerify = lazy(() => import("./pages/EmailVerify"));
const Callback = lazy(() => import("./pages/Callback"));
const Account = lazy(() => import("./pages/Account"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

/** Only `/account` needs a session; everything else works for guests. */
function RequireAuth({ children }: { children: ReactNode }) {
  const { isLoading, user } = useAuth();
  const location = useLocation();

  if (isLoading) return <LoadingPage />;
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

/** The look of the whole app: colours, animations and messages come from pixelkit. */
function Look({ children }: { children: ReactNode }) {
  const { mode, animations } = useSettings();
  return (
    <ThemeProvider app="maketabs" mode={mode}>
      <MotionProvider on={animations}>
        <ToastProvider>{children}</ToastProvider>
      </MotionProvider>
    </ThemeProvider>
  );
}

export default function App() {
  return (
    <SettingsProvider>
      <Look>
        <Broken>
          <QueryClientProvider client={queryClient}>
            <BrowserRouter>
              <AppLinks>
                <SignInPromptProvider>
                  <Suspense fallback={<LoadingPage />}>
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
                  </Suspense>
                </SignInPromptProvider>
              </AppLinks>
            </BrowserRouter>
          </QueryClientProvider>
        </Broken>
      </Look>
    </SettingsProvider>
  );
}
