import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { revokeStaffRole } from "../staff/panels/staffRoles/staffRolesApi";
import { SecurityActivityPage } from "./SecurityActivityPage";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(),
}));
vi.mock("../staff/panels/staffRoles/staffRolesApi", async original => ({
  ...await original<typeof import("../staff/panels/staffRoles/staffRolesApi")>(), revokeStaffRole: vi.fn().mockResolvedValue({}),
}));

it("shows descriptive security labels and a neutral fallback for unknown actions", async () => {
  const actions = ["auth.password_changed", "auth.mfa_recovery_used", "auth.hosted_idp_linked", "auth.future_action"];
  vi.mocked(memberRequest).mockResolvedValue({
    count: actions.length,
    results: actions.map((action, id) => ({ id, action, created_at: "2026-10-18T10:00:00Z" })),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter><QueryClientProvider client={client}><SecurityActivityPage /></QueryClientProvider></MemoryRouter>);
  for (const label of ["Password changed", "Recovery code used", "Hosted identity provider linked", "Account security event"]) {
    expect(await screen.findByRole("heading", { name: label })).toBeVisible();
  }
  expect(screen.queryByText(/future.action/i)).not.toBeInTheDocument();
  expect(memberRequest).toHaveBeenCalledWith("/member/security-activity/?page=1");
  // screens-08 F31: the remedies are on the screen a worried person opens.
  expect(screen.getByRole("link", { name: "Change your password" })).toHaveAttribute("href", "/reset-password?return=%2F"); // and back here (screens-08-r2 F2)
  expect(screen.getByRole("link", { name: "Sign out everywhere" })).toHaveAttribute("href", "/mfa#sessions"); // the words of the button there (r2 F7)
});

it("lists who was invited while the account was not safe and removes a role only after a second press", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ count: 0, results: [], invited_staff: [{ can_remove: true, membership_id: 5, makerspace_id: 2,
    space: "North Lab", person: "Cara", role: "Inventory Manager", invited_at: "2026-10-18T10:00:00Z", accepted_at: "2026-10-19T10:00:00Z",
    changed_at: "2026-10-20T10:00:00Z" }, { can_remove: false, membership_id: null, makerspace_id: 3, space: "South Lab", person: "",
    role: "", invited_at: null, accepted_at: null, changed_at: null }, { can_remove: false, membership_id: 9, makerspace_id: 2,
    space: "North Lab", person: "Dev", role: "Space Manager", invited_at: "2026-10-18T10:00:00Z", accepted_at: "2026-10-19T10:00:00Z",
    changed_at: null }] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter><QueryClientProvider client={client}><SecurityActivityPage /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText("Cara · Inventory Manager · North Lab")).toBeVisible();
  expect(screen.getByText(/Somebody else gave or changed this role again/)).toBeVisible();
  expect(screen.getByText(/Ask a manager of South Lab to look at its staff\./)).toBeVisible();
  expect(screen.getByText("Only the platform administrator can remove a Space Manager.")).toBeVisible();
  expect(screen.getAllByRole("button", { name: "Remove staff role" })).toHaveLength(1);
  expect(revokeStaffRole).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Remove staff role" }));
  expect(revokeStaffRole).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Yes, remove Cara's staff role" }));
  await vi.waitFor(() => expect(revokeStaffRole).toHaveBeenCalledWith(2, 5, "Invited while my account was not safe"));
});

it("keeps the invited person listed, shows the server's refusal and lets the owner try again", async () => {
  vi.mocked(revokeStaffRole).mockReset().mockRejectedValueOnce(new Error("Someone changed this role. Reload.")).mockResolvedValue({} as never);
  const row = { can_remove: true, membership_id: 5, makerspace_id: 2, space: "North Lab", person: "Cara", role: "Inventory Manager",
    invited_at: "2026-10-18T10:00:00Z", accepted_at: "2026-10-19T10:00:00Z", changed_at: null };
  vi.mocked(memberRequest).mockReset().mockResolvedValue({ count: 0, results: [], invited_staff: [row] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter><QueryClientProvider client={client}><SecurityActivityPage /></QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Remove staff role" }));
  fireEvent.click(screen.getByRole("button", { name: "Yes, remove Cara's staff role" }));
  expect(await screen.findByText("Someone changed this role. Reload.")).toBeVisible();
  expect(screen.getByText("Cara · Inventory Manager · North Lab")).toBeVisible();
  vi.mocked(memberRequest).mockResolvedValue({ count: 0, results: [], invited_staff: [] });
  fireEvent.click(screen.getByRole("button", { name: "Yes, remove Cara's staff role" }));
  await vi.waitFor(() => expect(screen.queryByText("Cara · Inventory Manager · North Lab")).not.toBeInTheDocument());
  expect(revokeStaffRole).toHaveBeenCalledTimes(2);
});
