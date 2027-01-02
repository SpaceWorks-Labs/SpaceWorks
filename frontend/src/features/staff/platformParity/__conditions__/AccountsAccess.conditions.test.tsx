import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../../lib/api";
import { StructuredApiError } from "../../../../lib/api/errors";
import { AccountsSection } from "../AccountsSection";

// UI-EDIT-B (decision 1122): superadmin user management. Community access (restrict, suspend, restore) is offered only
// for an account the people API accepts (a person with no staff role); the other kinds say why. Every change confirms
// with a reason, keeps the dialog on a refusal, and refreshes the account and the staff lists.
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
type Account = { id: number; username: string; account_kind: string; is_active: boolean; access_status: string; mfa_enabled: boolean; staff_role_count: number };
let account: Account;

function find() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><AccountsSection /></QueryClientProvider>);
  fireEvent.change(screen.getByRole("textbox", { name: "User name" }), { target: { value: account.username } });
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
  return invalidate;
}

beforeEach(() => {
  account = { id: 7, username: "ada", account_kind: "member", is_active: true, access_status: "active", mfa_enabled: false, staff_role_count: 0 };
  request.mockReset();
  request.mockImplementation(async (_path, init) => (init?.method === "POST" ? account : [account]) as never);
});

describe("superadmin account access, by account state", () => {
  it("active person without staff roles: restrict needs a reason, posts once and refreshes both lists", async () => {
    const invalidate = find();
    fireEvent.click(await screen.findByRole("button", { name: "Restrict…" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText(/cannot borrow or make new requests/)).toBeInTheDocument();
    const confirm = dialog.getByRole("button", { name: "Restrict account" });
    expect(confirm).toBeDisabled();
    fireEvent.change(dialog.getByRole("textbox", { name: "Reason" }), { target: { value: "Unpaid damage" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/users/7/restrict",
      { method: "POST", body: JSON.stringify({ status: "restricted", reason: "Unpaid damage" }) }, "platform"));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-roles"] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-accounts"] });
  });

  it("active person: suspend posts the suspended status", async () => {
    find();
    fireEvent.click(await screen.findByRole("button", { name: "Suspend…" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByRole("textbox", { name: "Reason" }), { target: { value: "Safety incident" } });
    fireEvent.click(dialog.getByRole("button", { name: "Suspend account" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/users/7/restrict",
      { method: "POST", body: JSON.stringify({ status: "suspended", reason: "Safety incident" }) }, "platform"));
  });

  it("restricted person: offers Restore access only", async () => {
    account = { ...account, access_status: "restricted" };
    find();
    fireEvent.click(await screen.findByRole("button", { name: "Restore access…" }));
    expect(screen.queryByRole("button", { name: "Restrict…" })).toBeNull();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Restore access" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/users/7/restore-access", { method: "POST", body: "{}" }, "platform"));
  });

  it("an account holding staff roles: no access controls, and the reason names the next step", async () => {
    account = { ...account, staff_role_count: 2 };
    find();
    expect(await screen.findByText(/Revoke them under Staff & roles before restricting or suspending it/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restrict…" })).toBeNull();
  });

  it("a platform operator account: no access controls, with the reason", async () => {
    account = { ...account, account_kind: "platform" };
    find();
    expect(await screen.findByText("Platform operator accounts are not restricted or suspended here.")).toBeInTheDocument();
  });

  it("a refusal keeps the dialog open with the typed reason and plain copy", async () => {
    request.mockImplementation(async (_path, init) => {
      if (init?.method === "POST") throw new StructuredApiError(403, { detail: "Staff and platform accounts cannot use community access changes." });
      return [account] as never;
    });
    find();
    fireEvent.click(await screen.findByRole("button", { name: "Suspend…" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByRole("textbox", { name: "Reason" }), { target: { value: "Safety incident" } });
    fireEvent.click(dialog.getByRole("button", { name: "Suspend account" }));
    expect(await dialog.findByText(/cannot use community access changes/)).toBeInTheDocument();
    expect(dialog.getByRole("textbox", { name: "Reason" })).toHaveValue("Safety incident");
  });
});
