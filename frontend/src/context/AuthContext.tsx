import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  type AuthSessionPayload,
  fetchCurrentSession,
  loginUser,
  logoutUser,
  refreshSessionSingleFlight,
  registerUser,
  switchActiveTenant,
} from "@/services/authClient";

interface AuthContextValue {
  session: AuthSessionPayload | null;
  csrfToken: string;
  isCheckingSession: boolean;
  sessionExpiredNotice: boolean;
  sessionWarningNotice: boolean;
  reconnectedNotice: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (input: {
    email: string;
    password: string;
    full_name: string;
    organization_name?: string;
  }) => Promise<void>;
  signOut: () => Promise<void>;
  refreshSession: () => Promise<void>;
  switchTenant: (tenantId: string) => Promise<void>;
  handleAuthFailure: (err: unknown) => void;
  clearSessionExpiredNotice: () => void;
  clearReconnectedNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSessionPayload | null>(null);
  const [csrfToken, setCsrfToken] = useState<string>("");
  const [isCheckingSession, setIsCheckingSession] = useState<boolean>(true);
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState<boolean>(false);
  const [sessionWarningNotice, setSessionWarningNotice] = useState<boolean>(false);
  const [reconnectedNotice, setReconnectedNotice] = useState<boolean>(false);

  useEffect(() => {
    const onRefreshed = (evt: Event) => {
      const detail = (evt as CustomEvent<AuthSessionPayload>).detail;
      if (detail) {
        setSession(detail);
        setCsrfToken(detail.csrf_token);
        setSessionExpiredNotice(false);
        setSessionWarningNotice(false);
        setReconnectedNotice(true);
      }
    };
    window.addEventListener("mizan:session-refreshed", onRefreshed);
    return () => window.removeEventListener("mizan:session-refreshed", onRefreshed);
  }, []);

  useEffect(() => {
    const expStr = session?.access_expires_at || session?.expires_at;
    if (!expStr) return;
    const expMs = Date.parse(expStr);
    if (Number.isNaN(expMs)) return;
    const delay = Math.max(5_000, expMs - Date.now() - 60_000);
    const warnTimer = window.setTimeout(() => {
      setSessionWarningNotice(true);
      void refreshSessionSingleFlight();
    }, delay);
    return () => window.clearTimeout(warnTimer);
  }, [session?.access_expires_at, session?.expires_at]);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const current = await fetchCurrentSession(controller.signal);
        setSession(current);
        setCsrfToken(current.csrf_token);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setSession(null);
        setCsrfToken("");
      } finally {
        setIsCheckingSession(false);
      }
    })();
    return () => controller.abort();
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const next = await loginUser(email, password);
    setSession(next);
    setCsrfToken(next.csrf_token);
    setSessionExpiredNotice(false);
  }, []);

  const signUp = useCallback(
    async (input: {
      email: string;
      password: string;
      full_name: string;
      organization_name?: string;
    }) => {
      const next = await registerUser(input);
      setSession(next);
      setCsrfToken(next.csrf_token);
      setSessionExpiredNotice(false);
    },
    [],
  );

  const signOut = useCallback(async () => {
    try {
      await logoutUser(csrfToken);
    } finally {
      setSession(null);
      setCsrfToken("");
      setSessionExpiredNotice(false);
    }
  }, [csrfToken]);

  const switchTenant = useCallback(
    async (tenantId: string) => {
      const updated = await switchActiveTenant(tenantId, csrfToken);
      setSession(updated);
      if (updated.csrf_token) {
        setCsrfToken(updated.csrf_token);
      }
    },
    [csrfToken],
  );

  const handleAuthFailure = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) {
      setSession(null);
      setCsrfToken("");
      setSessionExpiredNotice(true);
    }
  }, []);

  const clearSessionExpiredNotice = useCallback(() => {
    setSessionExpiredNotice(false);
  }, []);

  const clearReconnectedNotice = useCallback(() => {
    setReconnectedNotice(false);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        session,
        csrfToken,
        isCheckingSession,
        sessionExpiredNotice,
        sessionWarningNotice,
        reconnectedNotice,
        signIn,
        signUp,
        signOut,
        refreshSession: async () => {
          const current = await fetchCurrentSession();
          setSession(current);
          if (current?.csrf_token) {
            setCsrfToken(current.csrf_token);
          }
        },
        switchTenant,
        handleAuthFailure,
        clearSessionExpiredNotice,
        clearReconnectedNotice,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
