import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { KnownDevicesList } from "../KnownDevicesList";
import { LinkedSignInList } from "../LinkedSignInList";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: request,
}));
vi.mock("../LinkSignInProviders", () => ({ LinkSignInProviders: () => null }));

const date = "2026-10-01T10:00:00Z";
const workBrowser = [{ id: 4, label: "Work browser", created_at: date, last_verified_at: date, current: false }];
const devices = { remembered_days: 30, count: 1, next: null, previous: null, results: workBrowser, devices: workBrowser };
const providers = [{ provider: "google", created_at: date, updated_at: date }];
function mount(node: ReactNode) {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return vi.spyOn(client, "invalidateQueries");
}
async function confirm(action: string, label: string) {
  fireEvent.click(await screen.findByRole("button", { name: action }));
  return within(screen.getByRole("dialog")).getByRole("button", { name: label });
}
beforeEach(() => { request.mockReset(); });

it("cancels forgetting without writing and shows canonical copy for a vanished device", async () => {
  request.mockResolvedValueOnce(devices).mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Not found." }));
  mount(<KnownDevicesList />);
  await confirm("Forget Work browser", "Forget device");
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription("Work browser will need the extra check at its next sign-in. It stays signed in until then.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([["/auth/devices"]]);
  fireEvent.click(await confirm("Forget Work browser", "Forget device"));
  expect((await screen.findByRole("alert")).textContent).toBe("This item doesn't exist or you can't access it.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([["/auth/devices"], ["/auth/devices/4", { method: "DELETE" }]]);
});

it("offers a reload for a device outage and removes Retry after a session refusal", async () => {
  request.mockRejectedValueOnce(apiError(503, { detail: "Devices temporarily unavailable." }))
    .mockRejectedValueOnce(apiError(401, { code: "not_authenticated", detail: "Authentication credentials were not provided." }));
  mount(<KnownDevicesList />);
  expect(await screen.findByText("Devices temporarily unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Authentication credentials were not provided.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: /^Forget/ })).toBeNull();
  expect(request.mock.calls).toEqual([["/auth/devices"], ["/auth/devices"]]);
});

it("cancels unlinking and sends a single confirmed deletion while pending", async () => {
  let finish!: (result: undefined) => void;
  request.mockResolvedValueOnce(providers).mockReturnValueOnce(new Promise(resolve => { finish = resolve; })).mockResolvedValueOnce([]);
  const invalidate = mount(<LinkedSignInList />);
  await confirm("Unlink Google", "Unlink");
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription("You won't be able to sign in with Google until you link it again.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([["/auth/social/providers"]]);
  const submit = await confirm("Unlink Google", "Unlink");
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.click(submit);
  expect(request.mock.calls).toEqual([["/auth/social/providers"], ["/auth/social/providers/google", { method: "DELETE" }]]);
  finish(undefined);
  expect(await screen.findByText("Google is no longer linked.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["auth", "social-identities"] });
  expect(await screen.findByText("No sign-in accounts are linked.")).toBeVisible();
});

it("keeps the last sign-in method linked when deletion is refused", async () => {
  const detail = "Add another sign-in method before removing this one.";
  request.mockResolvedValueOnce(providers).mockRejectedValueOnce(apiError(409, { code: "last_credential", detail }));
  const invalidate = mount(<LinkedSignInList />);
  fireEvent.click(await confirm("Unlink Google", "Unlink"));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.getByRole("button", { name: "Unlink Google" })).toBeVisible();
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows that a previously removed sign-in provider is no longer linked", async () => {
  const detail = "That provider is not linked.";
  request.mockResolvedValueOnce(providers).mockRejectedValueOnce(apiError(404, { code: "identity_not_found", detail }));
  const invalidate = mount(<LinkedSignInList />);
  fireEvent.click(await confirm("Unlink Google", "Unlink"));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([["/auth/social/providers"], ["/auth/social/providers/google", { method: "DELETE" }]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("disables Forget while the confirmed request is pending and reloads the security queries", async () => {
  let finish!: (value: undefined) => void;
  request.mockResolvedValueOnce(devices).mockReturnValueOnce(new Promise<undefined>(resolve => { finish = resolve; }))
    .mockResolvedValueOnce({ ...devices, count: 0, results: [], devices: [] });
  const invalidate = mount(<KnownDevicesList />);
  const button = await confirm("Forget Work browser", "Forget device");
  fireEvent.click(button);
  await waitFor(() => expect(button).toBeDisabled());
  fireEvent.click(button);
  expect(request.mock.calls).toEqual([["/auth/devices"], ["/auth/devices/4", { method: "DELETE" }]]);
  finish(undefined);
  expect(await screen.findByText("No remembered devices yet.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["knownDevices"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
});

it("reloads the linked providers after an outage without showing controls during the failure", async () => {
  request.mockRejectedValueOnce(apiError(503, { detail: "Linked accounts temporarily unavailable." })).mockResolvedValueOnce(providers);
  mount(<LinkedSignInList />);
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText("Linked accounts temporarily unavailable.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Unlink Google" })).toBeNull();
  fireEvent.click(alert.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Unlink Google" })).toBeVisible();
  expect(request.mock.calls).toEqual([["/auth/social/providers"], ["/auth/social/providers"]]);
});
