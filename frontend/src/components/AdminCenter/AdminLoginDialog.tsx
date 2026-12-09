import { AlertCircle, Eye, EyeOff, Lock, ShieldCheck, X } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { TextField } from "@/components/ui/text-field";
import { useAuth } from "@/context/AuthContext";
import { adminLogin, ApiError, changeOwnPassword } from "@/services/authClient";

interface AdminLoginDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onAdminAuthenticated: () => void;
}

export function AdminLoginDialog({
  isOpen,
  onClose,
  onAdminAuthenticated,
}: AdminLoginDialogProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";
  const { refreshSession } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Forced first-login password change state
  const [mustChangePw, setMustChangePw] = useState(false);
  const [adminCsrf, setAdminCsrf] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleAdminLoginSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await adminLogin({ email: email.trim(), password });
      if (res.user.must_change_password) {
        setAdminCsrf(res.csrf_token);
        setMustChangePw(true);
        return;
      }
      await refreshSession();
      setPassword("");
      onAdminAuthenticated();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 403) {
          setErrorMsg(
            isAr
              ? "تم رفض الدخول: هذا الحساب لا يملك صلاحيات مدير المنصة."
              : "Access denied: platform administrator privileges are required.",
          );
        } else if (err.status === 429) {
          setErrorMsg(
            isAr
              ? "محاولات دخول متكررة. يرجى الانتظار والمحاولة لاحقاً."
              : "Too many login attempts. Please wait and try again.",
          );
        } else if (err.status === 401) {
          setErrorMsg(
            isAr
              ? "بيانات اعتماد مدير المنصة غير صحيحة."
              : "Invalid administrator email or password.",
          );
        } else {
          setErrorMsg(err.message);
        }
      } else {
        setErrorMsg(isAr ? "تعذّر الاتصال بالخادم." : "Network error while authenticating.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleForcedPasswordChange = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (newPassword.length < 12) {
      setErrorMsg(
        isAr
          ? "كلمة المرور الجديدة يجب أن تكون 12 حرفاً على الأقل."
          : "New password must be at least 12 characters.",
      );
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setErrorMsg(
        isAr ? "تأكيد كلمة المرور غير متطابق." : "Password confirmation does not match.",
      );
      return;
    }
    setBusy(true);
    try {
      await changeOwnPassword(
        { current_password: password, new_password: newPassword },
        adminCsrf,
      );
      await refreshSession();
      setPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      setMustChangePw(false);
      onAdminAuthenticated();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to update password.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-login-title"
      data-testid="admin-login-dialog"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-md rounded-[var(--md-sys-shape-extra-large)] bg-[var(--md-sys-color-surface)] p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--md-sys-color-primary-container)] text-[var(--md-sys-color-on-primary-container)]">
              {mustChangePw ? <Lock className="h-5 w-5" /> : <ShieldCheck className="h-5 w-5" />}
            </span>
            <div>
              <h2 id="admin-login-title" className="md-title-large text-[var(--md-sys-color-on-surface)]">
                {mustChangePw
                  ? isAr
                    ? "تغيير كلمة المرور الإلزامي"
                    : "Mandatory Password Change"
                  : isAr
                    ? "دخول إدارة المنصة"
                    : "Platform Admin Sign In"}
              </h2>
              <p className="md-body-small text-[var(--md-sys-color-on-surface-variant)]">
                {mustChangePw
                  ? isAr
                    ? "يرجى استبدال كلمة المرور المؤقتة للمتابعة إلى مركز الإدارة."
                    : "Replace your temporary password before opening the Admin Center."
                  : isAr
                    ? "مصادقة مستقلة محمية بصلاحيات مدير المنصة."
                    : "Independent server-verified platform administrator authentication."}
              </p>
            </div>
          </div>
          <IconButton
            onClick={onClose}
            aria-label={isAr ? "إغلاق" : "Close"}
            data-testid="admin-login-close"
          >
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        {errorMsg && (
          <div
            role="alert"
            data-testid="admin-login-error"
            className="mt-4 flex items-start gap-2 rounded-2xl bg-[var(--md-sys-color-error-container)] p-3 text-xs text-[var(--md-sys-color-on-error-container)]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {!mustChangePw ? (
          <form onSubmit={(e) => void handleAdminLoginSubmit(e)} className="mt-5 space-y-4">
            <TextField
              id="admin-login-email"
              type="email"
              required
              dir="ltr"
              autoComplete="username"
              label={isAr ? "بريد مدير المنصة" : "Administrator Email"}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <div className="relative">
              <TextField
                id="admin-login-password"
                type={showPassword ? "text" : "password"}
                required
                dir="ltr"
                autoComplete="current-password"
                label={isAr ? "كلمة المرور" : "Password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                data-testid="admin-toggle-password"
                className="absolute end-3 top-3.5 text-[var(--md-sys-color-on-surface-variant)]"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            <Button
              type="submit"
              variant="filled"
              disabled={busy}
              data-testid="admin-login-submit"
              className="w-full"
            >
              {busy
                ? isAr
                  ? "جارٍ التحقق..."
                  : "Authenticating..."
                : isAr
                  ? "دخول إلى مركز الإدارة"
                  : "Sign In to Admin Center"}
            </Button>
          </form>
        ) : (
          <form onSubmit={(e) => void handleForcedPasswordChange(e)} className="mt-5 space-y-4">
            <TextField
              id="admin-new-password"
              type={showPassword ? "text" : "password"}
              required
              dir="ltr"
              label={isAr ? "كلمة المرور الجديدة (12+ حرفاً)" : "New Strong Password (12+ chars)"}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
            <TextField
              id="admin-confirm-new-password"
              type={showPassword ? "text" : "password"}
              required
              dir="ltr"
              label={isAr ? "تأكيد كلمة المرور الجديدة" : "Confirm New Password"}
              value={confirmNewPassword}
              onChange={(e) => setConfirmNewPassword(e.target.value)}
            />
            <Button
              type="submit"
              variant="filled"
              disabled={busy}
              data-testid="admin-force-pw-submit"
              className="w-full"
            >
              {busy
                ? isAr
                  ? "جارٍ التحديث..."
                  : "Updating..."
                : isAr
                  ? "تحديث كلمة المرور والمتابعة"
                  : "Update Password & Enter Admin Center"}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
