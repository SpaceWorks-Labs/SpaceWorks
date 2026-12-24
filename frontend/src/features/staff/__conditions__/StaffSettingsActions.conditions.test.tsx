import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { fetchMe, refreshAccessToken, staffRequest, StructuredApiError } from "../../../lib/api";
import { PublicFirebaseSettings } from "../analytics/PublicFirebaseSettings";
import { BookingStaffInvitePage } from "../BookingStaffInvitePage";
import { BroadcastComposer } from "../BroadcastComposer";
import { EligibilitySettings } from "../eligibility/EligibilitySettings";
import { ItemEligibility } from "../eligibility/ItemEligibility";
import { NameStep } from "../firstRun/FirstRunSteps";
import { KioskStationSettings } from "../KioskStationSettings";
import type { Makerspace } from "../panels/shared";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn<typeof staffRequest>(), fetchMe: vi.fn<typeof fetchMe>(), refreshAccessToken: vi.fn<typeof refreshAccessToken>(),
}));

const request = vi.mocked(staffRequest);
const space: Makerspace = { id: 7, name: "Lab", slug: "lab", public_code: "LAB", telegram_group_chat_id: "",
  frontend_domain: null, hidden_from_central_directory: false };
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." });
const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "The service is temporarily unavailable." });

function mount(node: ReactNode) {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  render(<QueryClientProvider client={cache}>{node}</QueryClientProvider>);
  return { cache, invalidate };
}

const writes = () => request.mock.calls.filter(([, init]) => init?.method);
const button = (name: string) => screen.getByRole("button", { name });
const change = (name: string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
beforeEach(() => { request.mockReset(); });

it("keeps a booking invite after an outage and withholds Retry when acceptance is forbidden", async () => {
  const url = window.location.pathname + window.location.search + window.location.hash;
  const storageKey = "spaceworks.bookingStaffInvite";
  window.history.replaceState(null, "", "/staff/booking-invite#token=invite-test");
  vi.mocked(refreshAccessToken).mockResolvedValue(true);
  vi.mocked(fetchMe).mockResolvedValue({ username: "invitee", email_verified: true, role: "requester",
    is_superuser: false, must_change_password: false, makerspaces: [] });
  request.mockRejectedValueOnce(outage).mockRejectedValueOnce(permission);
  try {
    const { cache, invalidate } = mount(<MemoryRouter><BookingStaffInvitePage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Accept staff invitation" }));
    expect(await screen.findByText("The service is temporarily unavailable.")).toBeVisible();
    expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
    expect(window.sessionStorage.getItem(storageKey)).toBe("invite-test");
    fireEvent.click(button("Retry"));
    expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
    expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(request.mock.calls).toEqual(Array.from({ length: 2 }, () => ["/admin/booking-staff-invites/redeem/", {
      method: "POST", body: '{"token":"invite-test"}',
    }]));
    expect(invalidate).not.toHaveBeenCalled();
  } finally {
    window.sessionStorage.removeItem(storageKey);
    window.history.replaceState(null, "", url);
  }
});

it("cancels a broadcast before writing and offers Retry only for the outage", async () => {
  const errors = [outage, permission];
  request.mockImplementation(async (path, init) => {
    if (init?.method === "POST") throw errors.shift();
    if (String(path).includes("recipient-preview")) return { recipients: 3, limit: 2000 };
    return { plans: [], machine_types: [] };
  });
  const { cache, invalidate } = mount(<BroadcastComposer makerspaceId={7} />);
  await screen.findByRole("option", { name: "All plans" });
  await screen.findByText("Estimated recipients: 3 eligible members.");
  change("Title", "Room change");
  change("Message", "Meet in the annex");
  const confirm = () => {
    fireEvent.click(button("Send announcement"));
    return screen.getByRole("dialog", { name: "Send this announcement?" });
  };
  let dialog = confirm();
  expect(dialog).toHaveAccessibleDescription("This will go to all eligible members in this space. Estimated recipients: 3 eligible members.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  dialog = confirm();
  fireEvent.click(within(dialog).getByRole("button", { name: "Send announcement" }));
  expect(await within(dialog).findByText("The service is temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await within(dialog).findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual(Array.from({ length: 2 }, () => ["/notifications/broadcasts/7", {
    method: "POST", body: '{"title":"Room change","body":"Meet in the annex"}',
  }]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("keeps the setup wizard on the name step through field validation, outage and permission refusal", async () => {
  const detail = "Ensure this field has no more than 200 characters.";
  request.mockRejectedValueOnce(new StructuredApiError(400, { name: [detail] })).mockRejectedValueOnce(outage).mockRejectedValueOnce(permission);
  const advance = vi.fn<() => void>();
  const { cache, invalidate } = mount(<NameStep makerspace={space} onSaved={advance} />);
  const name = screen.getByLabelText("Space name");
  const form = name.closest("form");
  if (!form) throw new Error("Name step form missing");
  fireEvent.change(name, { target: { value: "  Makers Lab  " } });
  fireEvent.submit(form);
  expect(await screen.findByText(detail)).toBeVisible();
  expect(name).toHaveAccessibleDescription(expect.stringContaining(detail));
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  fireEvent.submit(form);
  expect(await screen.findByText("The service is temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(button("Retry"));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[2].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual(Array.from({ length: 3 }, () => ["/admin/makerspaces/7", { method: "PATCH", body: '{"name":"Makers Lab"}' }]));
  expect(advance).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
});

it("returns a rejected announcement title to the title field", async () => {
  const detail = "Ensure this field has no more than 200 characters.";
  request.mockImplementation(async (path, init) => {
    if (init?.method) throw new StructuredApiError(400, { title: [detail] });
    if (String(path).includes("recipient-preview")) return { recipients: 3, limit: 2000 };
    return { plans: [], machine_types: [] };
  });
  const { cache } = mount(<BroadcastComposer makerspaceId={7} />);
  await screen.findByText("Estimated recipients: 3 eligible members.");
  change("Title", "Room change");
  change("Message", "Meet in the annex");
  fireEvent.click(button("Send announcement"));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send announcement" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.getByLabelText("Title")).toHaveAccessibleDescription(detail);
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("keeps broadcast sending disabled when the feature is off", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "Member broadcasts are turned off." }));
  const { cache } = mount(<BroadcastComposer makerspaceId={7} />);
  expect(await screen.findByText("Member broadcasts are turned off.")).toBeVisible();
  expect(cache.getQueryState(["broadcast-options", 7])?.error).toMatchObject({ status: 404, code: "feature_disabled" });
  expect(button("Send announcement")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual([]);
});

it("places invalid kiosk station names on the name field and hides Retry after a refusal", async () => {
  const detail = "Ensure this field has no more than 160 characters.";
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(400, { name: [detail] });
    return { count: 0, results: [] };
  });
  const { cache } = mount(<KioskStationSettings makerspace={space} />);
  change("Name", "Desk");
  fireEvent.click(button("Create station"));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.getByLabelText("Name")).toHaveAccessibleDescription(detail);
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("requires confirmation to disable the chosen kiosk station and refreshes the station list", async () => {
  let enabled = true;
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "DELETE") enabled = false;
    return { count: 1, results: [{ id: 5, name: "Desk", kind: "handover", enabled, public_token: "t", version: 1, station_url: null }] };
  });
  const { invalidate } = mount(<KioskStationSettings makerspace={space} />);
  const open = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "Actions for Desk" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Disable/ }));
    return screen.getByRole("dialog", { name: "Disable station?" });
  };
  let dialog = await open();
  // The dialog goes on to warn about unsynced offline handovers (decision 2177).
  expect(dialog).toHaveAccessibleDescription(/^Desk is locked out until it is re-enabled with a new PIN\./);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Disable station" }));
  expect(await screen.findByRole("button", { name: "Re-enable with new PIN" })).toBeVisible();
  expect(writes()).toEqual([["/admin/kiosk-stations/5/", { method: "DELETE" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["kiosk-stations", 7] });
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action."],
  [404, "feature_disabled", "inventory.kiosk is turned off for this makerspace."],
] as const)("disables kiosk creation after the %s %s refusal", async (status, code, detail) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { cache } = mount(<KioskStationSettings makerspace={space} />);
  expect(await screen.findByText(detail)).toBeVisible();
  expect(cache.getQueryState(["kiosk-stations", 7])?.error).toMatchObject({ status, code });
  change("Name", "Desk");
  expect(button("Create station")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual([]);
});

const firebase = { api_key: "public", auth_domain: "", project_id: "lab-web", app_id: "public-app", messaging_sender_id: "123",
  measurement_id: "", vapid_public_key: "public-vapid" };
const firebasePath = "/admin/platform/firebase-web-settings";

it("puts nested Firebase validation on the project field without Retry", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(400, { config: { project_id: ["Use a Firebase project ID."] } });
    return { configured: true, config: firebase };
  });
  const { cache } = mount(<PublicFirebaseSettings />);
  await screen.findByDisplayValue("lab-web");
  change("Firebase project ID", "*");
  fireEvent.click(button("Save Firebase web settings"));
  expect(await screen.findByText("Use a Firebase project ID.")).toBeVisible();
  expect(screen.getByLabelText("Firebase project ID")).toHaveAccessibleDescription("Use a Firebase project ID.");
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("cancels clearing Firebase before writing, retries an outage, and shows the 403 refusal", async () => {
  const errors = [outage, permission];
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw errors.shift();
    return { configured: true, config: firebase };
  });
  const { cache, invalidate } = mount(<PublicFirebaseSettings />);
  await screen.findByDisplayValue("lab-web");
  const open = () => {
    fireEvent.click(button("Clear Firebase web settings"));
    return screen.getByRole("dialog", { name: "Clear Firebase web settings?" });
  };
  let dialog = open();
  expect(dialog).toHaveAccessibleDescription("Browser notifications, Firebase Analytics and Performance stop for every space on this platform until the settings are entered again.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  dialog = open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Clear" }));
  expect(await within(dialog).findByText("The service is temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await within(dialog).findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual(Array.from({ length: 2 }, () => [firebasePath, { method: "PATCH", body: '{"config":null}' }]));
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  ["area", <EligibilitySettings makerspaceId={7} />, "Save", ""],
  ["item", <ItemEligibility makerspaceId={7} area="booking" itemKey="room:4" />, "Save for this item", "room:4"],
] as const)("keeps an eligibility %s draft on its field, retries an outage and shows a 403 refusal", async (_scope, ui, saveLabel, itemKey) => {
  const errors = [new StructuredApiError(400, { code: "eligibility_invalid", min_age: ["min_age is out of range."] }), outage, permission];
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") throw errors.shift();
    return { areas: [{ area: "booking", legacy_audience: "members", default: { audience: "staff" }, item_prefix: "room",
      overrides: [{ item_key: "room:4", rule: { audience: "staff" } }] }], audiences: ["staff"] };
  });
  const { cache, invalidate } = mount(ui);
  const age = await screen.findByRole("spinbutton", { name: "Minimum age" });
  fireEvent.change(age, { target: { value: "31" } });
  fireEvent.click(button(saveLabel));
  expect(await screen.findByText("min_age is out of range.")).toBeVisible();
  expect(age).toHaveAccessibleDescription("min_age is out of range.");
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "eligibility_invalid" });
  fireEvent.click(button(saveLabel));
  expect(await screen.findByText("The service is temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(button("Retry"));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[2].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(age).toHaveValue(31);
  expect(writes()).toEqual(Array.from({ length: 3 }, () => ["/admin/makerspaces/7/eligibility/booking", {
    method: "PUT", body: JSON.stringify({ item_key: itemKey, rule: { audience: "staff", min_age: 31 } }),
  }]));
  expect(invalidate).not.toHaveBeenCalled();
});
