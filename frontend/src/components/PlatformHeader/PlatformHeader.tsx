import { Languages, LogOut, Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { SegmentedButton } from "@/components/ui/segmented-button";
import { type ThemeMode, useTheme } from "@/context/ThemeContext";
import type { SupportedLanguage } from "@/i18n";
import { cn } from "@/lib/utils";

interface PlatformHeaderProps {
  currentLanguage: SupportedLanguage;
  onToggleLanguage: () => void;
  onTripleClickLogo: () => void;
  isAuthenticated: boolean;
  isPlatformAdmin?: boolean;
  onOpenAdmin?: () => void;
  onOpenAuth?: (mode: "login" | "register") => void;
  onSignOut: () => void;
}

export function PlatformHeader({
  currentLanguage,
  onToggleLanguage,
  onTripleClickLogo,
  isAuthenticated,
  isPlatformAdmin: _isPlatformAdmin = false,
  onOpenAdmin: _onOpenAdmin,
  onOpenAuth,
  onSignOut,
}: PlatformHeaderProps) {
  const { t } = useTranslation("common");
  const { themeMode, setThemeMode } = useTheme();
  const clickTimestampsRef = useRef<number[]>([]);
  // M3 top app bar lifts to surface-container + level 2 once content scrolls under it.
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const handleLogoClick = () => {
    const now = Date.now();
    const recent = clickTimestampsRef.current.filter((ts) => now - ts <= 800);
    recent.push(now);
    clickTimestampsRef.current = recent;

    if (recent.length >= 3) {
      clickTimestampsRef.current = [];
      onTripleClickLogo();
    }
  };

  return (
    <header
      className={cn(
        "sticky top-0 z-40 bg-[var(--md-sys-color-surface)] transition-[background-color,box-shadow] duration-[var(--md-sys-motion-duration-medium1)] ease-[var(--md-sys-motion-easing-standard)]",
        scrolled && "bg-[var(--md-sys-color-surface-container)] md-elevation-2",
      )}
    >
      {/* M3 small top app bar: 64px, leading brand, trailing actions */}
      <div className="mx-auto flex min-h-16 max-w-[1920px] items-center justify-between gap-2 px-3 py-2 sm:gap-4 sm:px-4 lg:px-5">
        <div className="flex min-w-0 items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={handleLogoClick}
            aria-label={t("app.logoAriaLabel")}
            title={t("app.logoAriaLabel")}
            className="md-state-layer flex h-12 w-12 shrink-0 items-center justify-center rounded-[var(--md-sys-shape-large)] bg-[var(--md-sys-color-primary-container)] text-[var(--md-sys-color-on-primary-container)] focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-[var(--md-sys-color-secondary)]"
          >
            {/* Balance scale: a brass beam over a verdigris post, the meaning of "Mizan". */}
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M12 4v15M8 20h8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              <path d="M4 7h16" stroke="var(--color-brass)" strokeWidth="2" strokeLinecap="round" />
              <path
                d="M6 7l-2.6 5.5a2.6 2.6 0 0 0 5.2 0L6 7zM18 7l-2.6 5.5a2.6 2.6 0 0 0 5.2 0L18 7z"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinejoin="round"
              />
            </svg>
          </button>

          <div className="min-w-0">
            <span className="wordmark md-title-large block truncate text-[var(--md-sys-color-on-surface)]">
              {t("app.brandName")}
            </span>
            <p className="md-body-small hidden truncate text-[var(--md-sys-color-on-surface-variant)] sm:block">
              {t("app.brandSubtitle")}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1 sm:gap-2">
          <SegmentedButton
            testId="theme-selector"
            label={t("theme.label")}
            size="sm"
            value={themeMode}
            onChange={(mode) => setThemeMode(mode)}
            options={[
              {
                value: "light" as ThemeMode,
                icon: <Sun aria-hidden="true" />,
                label: t("theme.light"),
                ariaLabel: `${t("theme.label")}: ${t("theme.light")}`,
                testId: "theme-option-light",
                compact: true,
              },
              {
                value: "dark" as ThemeMode,
                icon: <Moon aria-hidden="true" />,
                label: t("theme.dark"),
                ariaLabel: `${t("theme.label")}: ${t("theme.dark")}`,
                testId: "theme-option-dark",
                compact: true,
              },
              {
                value: "system" as ThemeMode,
                icon: <Monitor aria-hidden="true" />,
                label: t("theme.system"),
                ariaLabel: `${t("theme.label")}: ${t("theme.system")}`,
                testId: "theme-option-system",
                compact: true,
              },
            ]}
          />

          <Button
            variant="text"
            size="sm"
            onClick={onToggleLanguage}
            aria-label={t("app.languageLabel")}
            data-testid="language-toggle"
            className="h-10 px-3"
          >
            <Languages aria-hidden="true" />
            <span className="hidden md:inline">
              {currentLanguage === "ar" ? t("app.switchToEnglish") : t("app.switchToArabic")}
            </span>
            <span className="md:hidden" aria-hidden="true">
              {currentLanguage === "ar" ? "EN" : "ع"}
            </span>
          </Button>

          {!isAuthenticated && onOpenAuth && (
            <div className="flex items-center gap-1.5">
              <Button
                variant="outlined"
                size="sm"
                onClick={() => onOpenAuth("login")}
                data-testid="navbar-login-btn"
                className="h-9 px-3"
              >
                {t("auth.loginAction")}
              </Button>
              <Button
                variant="filled"
                size="sm"
                onClick={() => onOpenAuth("register")}
                data-testid="navbar-signup-btn"
                className="h-9 px-3"
              >
                {t("auth.registerAction")}
              </Button>
            </div>
          )}

          {isAuthenticated && (
            <Button
              variant="tonal"
              size="sm"
              onClick={onSignOut}
              data-testid="logout-button"
              aria-label={t("auth.logoutAction")}
              className="h-10 w-10 px-0 sm:w-auto sm:px-4"
            >
              <LogOut aria-hidden="true" />
              <span className="hidden sm:inline">{t("auth.logoutAction")}</span>
            </Button>
          )}
        </div>
      </div>
    </header>
  );
}
