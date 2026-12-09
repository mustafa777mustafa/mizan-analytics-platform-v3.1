import { X } from "lucide-react";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import { AuthPanel } from "@/components/AuthPanel/AuthPanel";
import { IconButton } from "@/components/ui/icon-button";

interface AuthDialogProps {
  open: boolean;
  mode: "login" | "register";
  onClose: () => void;
}

export function AuthDialog({ open, mode, onClose }: AuthDialogProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={mode === "login" ? (isAr ? "تسجيل الدخول" : "Sign In") : isAr ? "إنشاء حساب" : "Create Account"}
      data-testid="auth-dialog"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="relative w-full max-w-xl">
        <IconButton
          onClick={onClose}
          aria-label={isAr ? "إغلاق" : "Close"}
          data-testid="auth-dialog-close"
          className="absolute end-3 top-3 z-10 bg-[var(--md-sys-color-surface-container)]"
        >
          <X className="h-4 w-4" />
        </IconButton>
        <AuthPanel initialMode={mode} onAuthenticated={onClose} />
      </div>
    </div>
  );
}
