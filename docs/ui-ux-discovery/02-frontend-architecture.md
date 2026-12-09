# 02 — Frontend Architecture

**Evidence Sources:** `frontend/package.json`, `frontend/src/App.tsx`, `frontend/src/context/AuthContext.tsx`, `frontend/src/context/ThemeContext.tsx`, `frontend/src/styles/tokens.css`, `frontend/src/i18n.ts`

---

## 1. Framework & Tooling Stack

| Layer | Package / File | Version (`package.json`) | Status | Confidence |
|---|---|---|---|---|
| UI Runtime | `react`, `react-dom` | `^19.0.0` | Fully implemented | Verified |
| Language | `typescript` | `^5.7.3` | Fully implemented | Verified |
| Build Tool | `vite`, `@vitejs/plugin-react` | `^6.1.1`, `^4.3.4` | Fully implemented | Verified |
| Styling | `tailwindcss`, `@tailwindcss/vite`, `tokens.css` | `^4.0.9` | Fully implemented | Verified |
| Localization | `i18next`, `react-i18next` | `^24.2.2`, `^15.4.1` | Fully implemented | Verified |
| Icons & Variants | `lucide-react`, `class-variance-authority`, `clsx`, `tailwind-merge` | `^0.475.0`, `^0.7.1`, `^2.1.1`, `^3.0.2` | Fully implemented | Verified |
| Testing | `vitest`, `@testing-library/react`, `@playwright/test` | `^3.0.7`, `^16.2.0`, `^1.50.1` | Fully implemented | Verified |

---

## 2. Application Shell & Context Providers

- **`App.tsx`:** Wraps `ThemeProvider` -> `AuthProvider` -> `PlatformContent`.
  - Unauthenticated (`!session`): renders `<LandingPage />` (which embeds `<AuthPanel />` at `#auth-portal`).
  - Authenticated (`session`): renders hero readiness header + `<WorkspaceShell />`.
  - Global bottom bar: `<BottomStatusBar />` (real `/api/v1/ready` health + architectural control badges) + `<footer>` + `<AdminEntryModal />`.
- **`AuthContext.tsx`:** Manages `session` (`AuthSessionPayload | null`), `csrfToken`, `signOut()`, `switchTenant()`, `handleAuthFailure()` (silent single-flight refresh on `401` via `refreshSessionSingleFlight` in `authClient.ts`), and `sessionWarningNotice` / `reconnectedNotice`.
- **`ThemeContext.tsx` & `tokens.css`:** Supports Light, Dark, and System themes using 3-layer CSS custom properties (`--primitive-*`, `--color-*`, `--radius-*`), with `.dark` overrides and `IBM Plex Sans Arabic` / `Fira Sans` typography.

---

## 3. Layout & Scroll Architecture

- `App.tsx`: `<div className="flex min-h-dvh w-full flex-col overflow-x-clip ...">` and `<main className="mx-auto w-full max-w-[1440px] min-w-0 flex-1 ...">`.
- `WorkspaceShell.tsx`: `<Card className="flex w-full min-w-0 flex-col overflow-hidden md:h-[calc(100dvh-9.5rem)] md:min-h-[540px]">` with `shrink-0` `CardHeader` and `min-h-0 min-w-0 flex-1 overflow-y-auto` `CardContent`.
- **Confidence:** Verified via direct inspection of `App.tsx`, `WorkspaceShell.tsx`, and `tokens.css`.
