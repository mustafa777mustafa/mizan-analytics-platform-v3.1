import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const deleteAdminUser = vi.fn();

vi.mock("@/services/authClient", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/authClient")>();
  return {
    ...actual,
    fetchAdminOverview: vi.fn(async () => ({
      total_tenants: 1,
      active_tenants: 1,
      total_users: 2,
      active_users: 2,
      active_sessions: 1,
    })),
    fetchCurrentSession: vi.fn(async () => ({ user: { id: "admin-1" } })),
    requestJson: vi.fn(async (path: string) => {
      if (path.startsWith("/api/v1/admin/users")) {
        return [
          {
            id: "admin-1",
            email: "admin@example.com",
            full_name: "Admin Self",
            status: "active",
            is_platform_admin: true,
            created_at: "2026-12-01T00:00:00Z",
          },
          {
            id: "user-2",
            email: "sara@example.com",
            full_name: "Sara Member",
            status: "active",
            is_platform_admin: false,
            created_at: "2026-12-02T00:00:00Z",
          },
        ];
      }
      return { error_registry: { total_recorded: 0, by_category: {}, recent: [] }, metrics: { counters: [] }, langfuse_traces: { total_spans: 0, recent_spans: [] } };
    }),
    deleteAdminUser: (...args: unknown[]) => deleteAdminUser(...args),
  };
});

vi.mock("@/services/healthClient", () => ({
  fetchReadiness: vi.fn(async () => ({ status: "ok", checks: {} })),
}));

import { AdminCenterView } from "@/components/AdminEntryModal/AdminCenterView";

async function openUsersSection() {
  render(<AdminCenterView csrfToken="csrf-token" workspaces={[]} />);
  const nav = screen.getByTestId("admin-section-nav");
  fireEvent.click(within(nav).getByText(/المستخدمون|Users/));
  await screen.findByText("Sara Member");
}

describe("AdminCenterView account deletion", () => {
  beforeEach(() => {
    deleteAdminUser.mockReset();
  });

  it("hides the delete action for the signed-in admin's own account", async () => {
    await openUsersSection();
    await waitFor(() => expect(screen.queryByTestId("admin-delete-user-admin-1")).not.toBeInTheDocument());
    expect(screen.getByTestId("admin-delete-user-user-2")).toBeInTheDocument();
  });

  it("confirm deletes via the API and removes the user from the list", async () => {
    deleteAdminUser.mockResolvedValue({
      user_id: "user-2",
      status: "deleted",
      memberships_removed: 1,
      sessions_revoked: 1,
    });
    await openUsersSection();
    fireEvent.click(screen.getByTestId("admin-delete-user-user-2"));
    const dialog = screen.getByTestId("admin-delete-user-dialog");
    expect(dialog).toHaveTextContent("sara@example.com");
    fireEvent.click(screen.getByTestId("admin-delete-user-dialog-confirm"));

    await waitFor(() => expect(deleteAdminUser).toHaveBeenCalledWith("user-2", "csrf-token"));
    await waitFor(() => expect(screen.queryByText("Sara Member")).not.toBeInTheDocument());
    expect(screen.queryByTestId("admin-delete-user-dialog")).not.toBeInTheDocument();
  });

  it("cancel closes the dialog without calling the API", async () => {
    await openUsersSection();
    fireEvent.click(screen.getByTestId("admin-delete-user-user-2"));
    fireEvent.click(screen.getByTestId("admin-delete-user-dialog-cancel"));
    expect(screen.queryByTestId("admin-delete-user-dialog")).not.toBeInTheDocument();
    expect(deleteAdminUser).not.toHaveBeenCalled();
    expect(screen.getByText("Sara Member")).toBeInTheDocument();
  });

  it("shows the server error inside the dialog and keeps the user", async () => {
    const { ApiError } = await import("@/services/authClient");
    deleteAdminUser.mockRejectedValue(
      new ApiError(409, "User is the sole owner of a shared workspace."),
    );
    await openUsersSection();
    fireEvent.click(screen.getByTestId("admin-delete-user-user-2"));
    fireEvent.click(screen.getByTestId("admin-delete-user-dialog-confirm"));
    const dialog = await screen.findByTestId("admin-delete-user-dialog");
    await within(dialog).findByText(/sole owner/);
    expect(screen.getByText("Sara Member")).toBeInTheDocument();
  });
});
