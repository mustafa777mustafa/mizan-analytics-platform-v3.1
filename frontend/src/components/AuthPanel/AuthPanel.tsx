import { AlertCircle, Eye, EyeOff } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { tabId, tabPanelId, Tabs } from "@/components/ui/tabs";
import { TextField } from "@/components/ui/text-field";
import { useAuth } from "@/context/AuthContext";
import { ApiError } from "@/services/authClient";

type AuthMode = "login" | "register";

export interface AuthPanelProps {
  initialMode?: AuthMode;
  onAuthenticated?: () => void;
}

export function AuthPanel({ initialMode = "login", onAuthenticated }: AuthPanelProps) {
  const { t, i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";
  const { signIn, signUp, sessionExpiredNotice, clearSessionExpiredNotice } = useAuth();

  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    setMode(initialMode);
    setErrorMessage(null);
  }, [initialMode]);

  const errorBannerRef = useRef<HTMLDivElement>(null);

  const showError = (message: string) => {
    setErrorMessage(message);
    queueMicrotask(() => errorBannerRef.current?.focus());
  };

  const mapAuthError = (err: unknown, currentMode: AuthMode): string => {
    if (err instanceof ApiError) {
      if (err.status === 429) return t("auth.errors.rateLimited");
      if (err.status === 401) {
        return currentMode === "login"
          ? t("auth.errors.invalidCredentials")
          : t("auth.errors.sessionExpired");
      }
      if (err.status === 403) return t("auth.errors.forbidden");
      if (err.status === 400 || err.status === 422) {
        return t("auth.errors.registrationRejected");
      }
    }
    return t("auth.errors.networkError");
  };

  const handleModeChange = (nextMode: AuthMode) => {
    setMode(nextMode);
    setErrorMessage(null);
    clearSessionExpiredNotice();
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    clearSessionExpiredNotice();

    if (mode === "register" && password.trim().length < 12) {
      showError(t("auth.errors.passwordTooShort"));
      return;
    }
    if (mode === "register" && password !== confirmPassword) {
      showError(
        isAr ? "تأكيد كلمة المرور غير متطابق." : "Password confirmation does not match.",
      );
      return;
    }

    setIsSubmitting(true);
    try {
      if (mode === "login") {
        await signIn(email, password);
      } else {
        await signUp({
          email,
          password,
          full_name: fullName,
          organization_name: organizationName.trim() || undefined,
        });
      }
      setPassword("");
      setConfirmPassword("");
      onAuthenticated?.();
    } catch (err) {
      showError(mapAuthError(err, mode));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Card
      variant="outlined"
      className="mx-auto w-full max-w-xl bg-[var(--md-sys-color-surface-container-lowest)] [--md-text-field-container:var(--md-sys-color-surface-container-lowest)]"
      data-testid="auth-panel"
    >
      <Tabs
        idBase="auth"
        label={t("auth.loginTab")}
        value={mode}
        onChange={handleModeChange}
        fullWidth
        items={[
          { value: "login", label: t("auth.loginTab"), testId: "tab-login" },
          { value: "register", label: t("auth.registerTab"), testId: "tab-register" },
        ]}
        className="rounded-t-[var(--md-sys-shape-large)]"
      />

      <div
        role="tabpanel"
        id={tabPanelId("auth", mode)}
        aria-labelledby={tabId("auth", mode)}
        className="space-y-5 p-5 sm:p-6"
      >
        <div className="space-y-1">
          <CardTitle className="md-title-large">
            {mode === "login" ? t("auth.loginTitle") : t("auth.registerTitle")}
          </CardTitle>
          <CardDescription>
            {mode === "login" ? t("auth.loginSubtitle") : t("auth.registerSubtitle")}
          </CardDescription>
        </div>

        {sessionExpiredNotice && (
          <div
            role="status"
            data-testid="session-expired-banner"
            className="rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-tertiary-container)] p-3 text-[var(--md-sys-color-on-tertiary-container)]"
          >
            <p className="md-title-small">{t("auth.sessionExpiredTitle")}</p>
            <p className="md-body-small mt-0.5">{t("auth.sessionExpiredDescription")}</p>
          </div>
        )}

        {errorMessage && (
          <div
            ref={errorBannerRef}
            role="alert"
            tabIndex={-1}
            data-testid="auth-error-banner"
            className="flex items-start gap-3 rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-error-container)] p-3 text-[var(--md-sys-color-on-error-container)]"
          >
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <div>
              <p className="md-title-small">{t("auth.errorSummaryTitle")}</p>
              <p className="md-body-small">{errorMessage}</p>
            </div>
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
          {mode === "register" && (
            <>
              <TextField
                id="auth-full-name"
                name="full_name"
                type="text"
                autoComplete="name"
                required
                label={t("auth.fullNameLabel")}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder={t("auth.fullNamePlaceholder")}
              />
              <TextField
                id="auth-org-name"
                name="organization_name"
                type="text"
                autoComplete="organization"
                label={t("auth.organizationLabel")}
                value={organizationName}
                onChange={(e) => setOrganizationName(e.target.value)}
                placeholder={t("auth.organizationPlaceholder")}
              />
            </>
          )}

          <TextField
            id="auth-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            dir="ltr"
            label={t("auth.emailLabel")}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder={t("auth.emailPlaceholder")}
          />

          <div className="relative">
            <TextField
              id="auth-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
              dir="ltr"
              label={t("auth.passwordLabel")}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              supportingText={mode === "register" ? t("auth.passwordHint") : undefined}
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? (isAr ? "إخفاء كلمة المرور" : "Hide password") : isAr ? "إظهار كلمة المرور" : "Show password"}
              data-testid="toggle-password-visibility"
              className="absolute end-3 top-3.5 text-[var(--md-sys-color-on-surface-variant)] hover:text-[var(--md-sys-color-on-surface)]"
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>

          {mode === "register" && (
            <TextField
              id="auth-confirm-password"
              name="confirm_password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              required
              dir="ltr"
              label={isAr ? "تأكيد كلمة المرور" : "Confirm Password"}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
          )}

          <Button
            type="submit"
            variant="filled"
            disabled={isSubmitting}
            data-testid="auth-submit"
            className="w-full"
          >
            {mode === "login"
              ? isSubmitting
                ? t("auth.loggingInAction")
                : t("auth.loginAction")
              : isSubmitting
                ? t("auth.registeringAction")
                : t("auth.registerAction")}
          </Button>
        </form>
      </div>
    </Card>
  );
}
