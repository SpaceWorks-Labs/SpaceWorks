import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../../lib/api";
import { PresenceCheckIn } from "../PresenceCheckIn";

vi.mock("../../../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/member-cards/presence-check-in";

it("posts the selected duration once while pending without changing unrelated caches", async () => {
  let finish!: (value: unknown) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { invalidate } = mount(<PresenceCheckIn makerspaceId={3} payload="desk-token" />);
  fireEvent.change(screen.getByRole("combobox", { name: "Stay" }), { target: { value: "240" } });
  fireEvent.click(screen.getByRole("button", { name: "Check in at the space" }));
  const pending = await screen.findByRole("button", { name: "Checking in…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({
    payload: "desk-token", duration_minutes: 240,
  }) });
  finish({ session_id: 13, account_id: 7 });
  expect(await screen.findByText("Checked in for 4 hours.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Check in at the space" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("offers no enabled check-in before a scan", () => {
  mount(<PresenceCheckIn makerspaceId={3} payload="" />);
  expect(screen.getByRole("button", { name: "Check in at the space" })).toBeDisabled();
  expect(request).not.toHaveBeenCalled();
});

it("offers the default presence presets rather than an unsupported eight-hour duration", () => {
  mount(<PresenceCheckIn makerspaceId={3} payload="desk-token" />);
  expect(screen.getAllByRole("option").map(option => (option as HTMLOptionElement).value)).toEqual(["60", "120", "180", "240"]);
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [403, "presence_permission_denied", "Presence permission is required here.", "Presence permission is required here."],
  [403, "membership_inactive", "This membership is not active.", "This membership is not active."],
  [403, "account_inactive", "An active signed-in account is required.", "An active signed-in account is required."],
  [403, "waiver_acceptance_required", "Accept the current makerspace waiver first.", "Accept the current makerspace waiver first."],
] as const)("shows the exact %s %s check-in refusal without Retry", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { client } = mount(<PresenceCheckIn makerspaceId={3} payload="desk-token" />);
  fireEvent.click(screen.getByRole("button", { name: "Check in at the space" }));
  const alert = await screen.findByRole("alert");
  expect(client.getMutationCache().getAll()).toHaveLength(1);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(alert.textContent).toBe(message);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("keeps the duration control tied to the invalid_preset refusal", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { code: "invalid_preset", detail: "Choose one of this makerspace's presence presets." }));
  const { client } = mount(<PresenceCheckIn makerspaceId={3} payload="desk-token" />);
  const stay = screen.getByRole("combobox", { name: "Stay" });
  fireEvent.click(screen.getByRole("button", { name: "Check in at the space" }));
  expect(await screen.findByText("Choose one of this makerspace's presence presets.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "invalid_preset" });
  expect(stay).toHaveAccessibleDescription("Choose one of this makerspace's presence presets.");
});
