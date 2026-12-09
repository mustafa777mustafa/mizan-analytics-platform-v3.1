import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { AdminLoginDialog } from "@/components/AdminCenter/AdminLoginDialog";
import { AuthDialog } from "@/components/AuthPanel/AuthDialog";
import { BottomStatusBar } from "@/components/BottomStatusBar/BottomStatusBar";
import { LandingPage } from "@/components/LandingPage/LandingPage";
import { PlatformHeader } from "@/components/PlatformHeader/PlatformHeader";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { ThemeProvider } from "@/context/ThemeContext";
import { type SupportedLanguage } from "@/i18n";
import { fetchReadiness, type ReadinessPayload } from "@/services/healthClient";

// The authenticated workspace and the admin center are large; load them on demand so
// the landing/login page ships a small initial bundle.
const loadWorkspaceShell = () => import("@/components/WorkspaceShell/WorkspaceShell");
const WorkspaceShell = lazy(() =>
  loadWorkspaceShell().then((m) => ({
    default: m.WorkspaceShell,
  })),
);
const AdminLayout = lazy(() =>
  import("@/components/AdminCenter/AdminLayout").then((m) => ({
    default: m.AdminLayout,
  })),
);

function PanelLoading({ label }: { label: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-[320px] flex-col items-center justify-center gap-4 rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-surface-container-low)] md-body-medium text-[var(--md-sys-color-on-surface-variant)]"
    >
      {/* M3 circular progress indicator (indeterminate). */}
      <span
        aria-hidden="true"
        className="h-10 w-10 animate-spin rounded-full border-4 border-[var(--md-sys-color-secondary-container)] border-t-[var(--md-sys-color-primary)] motion-reduce:animate-none"
      />
      {label}
    </div>
  );
}

function PlatformContent() {
  const { t, i18n } = useTranslation("common");
  const {
    session,
    isCheckingSession,
    signOut,
    sessionWarningNotice,
    reconnectedNotice,
    clearReconnectedNotice,
  } = useAuth();
  const currentLanguage: SupportedLanguage = i18n.language === "en" ? "en" : "ar";

  const [readiness, setReadiness] = useState<ReadinessPayload | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<string | null>(null);
  const [isAdminLoginOpen, setIsAdminLoginOpen] = useState<boolean>(false);
  const [authDialogMode, setAuthDialogMode] = useState<"login" | "register" | null>(null);
  const [pathname, setPathname] = useState<string>(() =>
    typeof window !== "undefined" ? window.location.pathname : "/",
  );

  const navigateTo = useCallback((nextPath: string) => {
    if (typeof window !== "undefined" && window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    setPathname(nextPath);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const handlePopState = () => {
      setPathname(window.location.pathname);
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const loadReadiness = useCallback(async (signal?: AbortSignal) => {
    setIsLoading(true);
    setError(null);
    try {
      const payload = await fetchReadiness(signal);
      setReadiness(payload);
      setLastCheckedAt(new Date(payload.timestamp).toLocaleTimeString());
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setError(err instanceof Error ? err.message : "unknown_error");
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Prefetch the workspace chunk while the visitor is on the landing/login page,
  // so signing in swaps straight to the workspace instead of a loading state.
  useEffect(() => {
    void loadWorkspaceShell().catch(() => undefined);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadReadiness(controller.signal);
    return () => controller.abort();
  }, [loadReadiness]);

  const handleToggleLanguage = () => {
    const nextLanguage: SupportedLanguage = currentLanguage === "ar" ? "en" : "ar";
    void i18n.changeLanguage(nextLanguage);
  };

  if (pathname === "/platform-admin") {
    return (
      <>
        <Suspense
          fallback={
            <div className="min-h-screen bg-[var(--md-sys-color-background)] p-6">
              <PanelLoading label={t("loading.admin", { defaultValue: "Loading Admin Center..." })} />
            </div>
          }
        >
          <AdminLayout
            onExitAdmin={() => navigateTo("/")}
            onOpenAdminLogin={() => setIsAdminLoginOpen(true)}
          />
        </Suspense>
        <AdminLoginDialog
          isOpen={isAdminLoginOpen}
          onClose={() => setIsAdminLoginOpen(false)}
          onAdminAuthenticated={() => {
            setIsAdminLoginOpen(false);
            navigateTo("/platform-admin");
          }}
        />
      </>
    );
  }

  return (
    <div className="flex min-h-dvh w-full flex-col overflow-x-clip bg-[var(--md-sys-color-surface)] text-[var(--md-sys-color-on-surface)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:start-4 focus:top-4 focus:z-50 focus:rounded-[var(--md-sys-shape-full)] focus:bg-[var(--md-sys-color-primary)] focus:px-6 focus:py-2.5 focus:text-sm focus:font-medium focus:text-[var(--md-sys-color-on-primary)] focus:md-elevation-3"
      >
        {t("app.skipToContent")}
      </a>

      <PlatformHeader
        currentLanguage={currentLanguage}
        onToggleLanguage={handleToggleLanguage}
        onTripleClickLogo={() => setIsAdminLoginOpen(true)}
        isAuthenticated={Boolean(session)}
        isPlatformAdmin={Boolean(session?.user.is_platform_admin)}
        onOpenAdmin={() => setIsAdminLoginOpen(true)}
        onOpenAuth={(mode) => setAuthDialogMode(mode)}
        onSignOut={() => void signOut()}
      />

      <main
        id="main-content"
        className="mx-auto w-full max-w-[1920px] min-w-0 flex-1 space-y-4 px-3 py-3 sm:space-y-5 sm:px-4 sm:py-4 lg:px-5"
      >
        {reconnectedNotice && (
          <div
            role="status"
            data-testid="session-reconnected-banner"
            className="flex items-center justify-between gap-3 rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-success-container)] py-2 ps-4 pe-2 md-body-medium text-[var(--md-sys-color-on-success-container)]"
          >
            <span>
              {currentLanguage === "ar"
                ? "تم تجديد الجلسة تلقائياً واستعادة سياق التحليل دون فقدان التقدم."
                : "Session renewed silently. Your analysis progress has been preserved."}
            </span>
            <button
              type="button"
              onClick={clearReconnectedNotice}
              className="md-state-layer h-8 shrink-0 rounded-[var(--md-sys-shape-full)] px-3 font-medium"
            >
              {currentLanguage === "ar" ? "إغلاق" : "Dismiss"}
            </button>
          </div>
        )}
        {sessionWarningNotice && !reconnectedNotice && (
          <div
            role="status"
            data-testid="session-expiring-banner"
            className="rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-warning-container)] px-4 py-2.5 md-body-medium text-[var(--md-sys-color-on-warning-container)]"
          >
            {currentLanguage === "ar"
              ? "جلسة الدخول تقترب من انتهاء الصلاحية؛ جارٍ التجديد التلقائي..."
              : "Session access token nearing expiration; renewing silently..."}
          </div>
        )}

        {session ? (
          <Suspense
            fallback={
              <PanelLoading
                label={currentLanguage === "ar" ? "جارٍ تحميل مساحة العمل..." : "Loading workspace..."}
              />
            }
          >
            <WorkspaceShell />
          </Suspense>
        ) : (
          <>
            {isCheckingSession && (
              <p role="status" className="md-body-small text-[var(--md-sys-color-on-surface-variant)]">
                {t("auth.checkingSession")}
              </p>
            )}
            <LandingPage onOpenAuth={(mode) => setAuthDialogMode(mode)} />
            <AuthDialog
              open={authDialogMode !== null}
              mode={authDialogMode ?? "login"}
              onClose={() => setAuthDialogMode(null)}
            />
          </>
        )}

      </main>

      <BottomStatusBar
        data={readiness}
        isLoading={isLoading}
        error={error}
        lastCheckedAt={lastCheckedAt}
        onRetry={() => void loadReadiness()}
      />

      <footer className="bg-[var(--md-sys-color-surface-container)] py-3">
        <div className="mx-auto w-full max-w-[1920px] px-3 md-body-small text-[var(--md-sys-color-on-surface-variant)] sm:px-4 lg:px-5">
          {t("footer.notice")}
        </div>
      </footer>

      <AdminLoginDialog
        isOpen={isAdminLoginOpen}
        onClose={() => setIsAdminLoginOpen(false)}
        onAdminAuthenticated={() => {
          setIsAdminLoginOpen(false);
          navigateTo("/platform-admin");
        }}
      />
    </div>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <PlatformContent />
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
