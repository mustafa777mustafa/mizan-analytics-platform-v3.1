import { fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it, vi } from "vitest";

import { AuthDialog } from "@/components/AuthPanel/AuthDialog";
import { LandingPage } from "@/components/LandingPage/LandingPage";
import { PlatformHeader } from "@/components/PlatformHeader/PlatformHeader";
import { AuthProvider } from "@/context/AuthContext";
import { ThemeProvider } from "@/context/ThemeContext";
import i18n from "@/i18n";

describe("LandingPage & Navbar-controlled Auth Dialogs", () => {
  it("hides Login and Sign Up dialogs by default and opens/closes them via Navbar buttons", () => {
    let mode: "login" | "register" | null = null;
    const setMode = vi.fn((m: "login" | "register" | null) => {
      mode = m;
    });

    const { rerender } = render(
      <ThemeProvider>
        <I18nextProvider i18n={i18n}>
          <AuthProvider>
            <PlatformHeader
              currentLanguage="en"
              isAuthenticated={false}
              onToggleLanguage={vi.fn()}
              onTripleClickLogo={vi.fn()}
              onOpenAuth={(m) => setMode(m)}
              onSignOut={vi.fn()}
            />
            <LandingPage onOpenAuth={(m) => setMode(m)} />
            <AuthDialog open={mode !== null} mode={mode ?? "login"} onClose={() => setMode(null)} />
          </AuthProvider>
        </I18nextProvider>
      </ThemeProvider>,
    );

    // Neither dialog is visible on initial load
    expect(screen.queryByTestId("auth-dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("auth-panel")).not.toBeInTheDocument();

    // Navbar Login opens Login dialog
    fireEvent.click(screen.getByTestId("navbar-login-btn"));
    expect(setMode).toHaveBeenCalledWith("login");

    rerender(
      <ThemeProvider>
        <I18nextProvider i18n={i18n}>
          <AuthProvider>
            <PlatformHeader
              currentLanguage="en"
              isAuthenticated={false}
              onToggleLanguage={vi.fn()}
              onTripleClickLogo={vi.fn()}
              onOpenAuth={(m) => setMode(m)}
              onSignOut={vi.fn()}
            />
            <LandingPage onOpenAuth={(m) => setMode(m)} />
            <AuthDialog open={true} mode="login" onClose={() => setMode(null)} />
          </AuthProvider>
        </I18nextProvider>
      </ThemeProvider>,
    );
    expect(screen.getByTestId("auth-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("auth-panel")).toBeInTheDocument();
    expect(screen.getByTestId("toggle-password-visibility")).toBeInTheDocument();

    // Escape closes dialog
    fireEvent.keyDown(window, { key: "Escape" });
    expect(setMode).toHaveBeenCalledWith(null);

    // Navbar Sign Up opens Sign Up dialog with password confirmation
    fireEvent.click(screen.getByTestId("navbar-signup-btn"));
    expect(setMode).toHaveBeenCalledWith("register");

    rerender(
      <ThemeProvider>
        <I18nextProvider i18n={i18n}>
          <AuthProvider>
            <PlatformHeader
              currentLanguage="en"
              isAuthenticated={false}
              onToggleLanguage={vi.fn()}
              onTripleClickLogo={vi.fn()}
              onOpenAuth={(m) => setMode(m)}
              onSignOut={vi.fn()}
            />
            <LandingPage onOpenAuth={(m) => setMode(m)} />
            <AuthDialog open={true} mode="register" onClose={() => setMode(null)} />
          </AuthProvider>
        </I18nextProvider>
      </ThemeProvider>,
    );
    expect(document.getElementById("auth-confirm-password")).toBeInTheDocument();
  });
});
