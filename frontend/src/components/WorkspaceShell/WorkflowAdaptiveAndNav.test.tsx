import { fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it, vi } from "vitest";

import { PlatformHeader } from "@/components/PlatformHeader/PlatformHeader";
import { ThemeProvider } from "@/context/ThemeContext";
import i18n from "@/i18n";

describe("PlatformHeader triple-click admin entry & hidden admin link", () => {
  it("opens admin login only via triple-click, ignores Alt+Shift+A, and hides admin button from navbar", () => {
    const onTriple = vi.fn();
    render(
      <ThemeProvider>
        <I18nextProvider i18n={i18n}>
          <PlatformHeader
            currentLanguage="en"
            isAuthenticated={true}
            isPlatformAdmin={true}
            onToggleLanguage={vi.fn()}
            onSignOut={vi.fn()}
            onOpenAdmin={vi.fn()}
            onTripleClickLogo={onTriple}
          />
        </I18nextProvider>
      </ThemeProvider>,
    );

    expect(screen.queryByTestId("admin-nav-button")).not.toBeInTheDocument();

    const logoBtn = screen.getByRole("button", { name: /ميزان|Mizan/i });
    fireEvent.keyDown(logoBtn, { key: "A", altKey: true, shiftKey: true });
    expect(onTriple).not.toHaveBeenCalled();

    fireEvent.click(logoBtn);
    expect(onTriple).not.toHaveBeenCalled();
    fireEvent.click(logoBtn);
    expect(onTriple).not.toHaveBeenCalled();
    fireEvent.click(logoBtn);
    expect(onTriple).toHaveBeenCalledTimes(1);
  });
});
