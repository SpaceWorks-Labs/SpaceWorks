import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { walletKeys, type WalletScope } from "../api";
import { WalletCredentialsCard } from "../WalletCredentialsCard";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: request,
}));
const scope = { kind: "space", makerspaceId: 3 } as const;
const path = "/admin/makerspaces/3/wallet-credentials";
const current = { apple: { configured: true, pass_type_id: "pass.example.test" }, google: { configured: false } };
const cleared = { apple: { configured: false }, google: { configured: false }, effective: { apple: "platform", google: null } };
function mount(target: WalletScope = scope) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><WalletCredentialsCard scope={target} /></QueryClientProvider>);
  return { client, invalidate };
}
async function removing() {
  fireEvent.click(await screen.findByRole("button", { name: "Remove…" }));
  return within(screen.getByRole("dialog", { name: "Remove the Apple Wallet credentials?" }));
}
beforeEach(() => request.mockReset());

it("sends no clear on Cancel and updates the cached credentials and audit after a single clear", async () => {
  let complete!: (value: object) => void;
  request.mockResolvedValueOnce(current).mockReturnValueOnce(new Promise<object>(resolve => { complete = resolve; }));
  const { client, invalidate } = mount();
  const dialog = await removing();
  expect(dialog.getByText("New Apple Wallet passes stop being signed with these credentials straight away. The secrets are not kept, so restoring them means entering them again.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[path]]);
  fireEvent.click((await removing()).getByRole("button", { name: "Remove credentials" }));
  const pending = await screen.findByRole("button", { name: "Remove…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls).toEqual([[path], [path, { method: "PATCH", body: '{"clear_apple":true}' }]]);
  complete(cleared);
  expect(await screen.findByText("Using the platform's credentials.")).toBeVisible();
  expect(client.getQueryData(walletKeys.scope(scope))).toEqual(cleared);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["audit"] });
});

it("leaves credential controls hidden on an authorization refusal", async () => {
  const detail = "You do not have permission to perform this action.";
  request.mockRejectedValueOnce(apiError(403, { code: "permission_denied", detail }));
  const first = mount();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: /credentials|retry/i })).toBeNull();
  expect(first.client.getQueryData(walletKeys.scope(scope))).toBeUndefined();
});

it("leaves credential controls hidden when both wallet surfaces are off", async () => {
  const detail = "membership is turned off for this makerspace.";
  request.mockRejectedValueOnce(apiError(404, { code: "module_disabled", detail, module: "membership" }));
  mount();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: /credentials|retry/i })).toBeNull();
});

it("keeps existing credentials after the platform requires fresh proof", async () => {
  const detail = "Confirm your identity to continue. Verification lasts ten minutes.";
  request.mockResolvedValueOnce(current).mockRejectedValueOnce(apiError(403, { code: "recent_reauth_required", detail }));
  const { client, invalidate } = mount({ kind: "platform" });
  fireEvent.click((await removing()).getByRole("button", { name: "Remove credentials" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryData(walletKeys.scope({ kind: "platform" }))).toEqual(current);
  expect(invalidate).not.toHaveBeenCalled();
});
