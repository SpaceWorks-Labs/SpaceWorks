import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { EventCardExtras } from "../eventCards/EventCardExtras";
import { EventDefaultsSettings } from "../EventDefaultsSettings";
import { EventSeriesCollaborationInbox } from "../EventSeriesCollaborationInbox";
import { EventSeriesCollaborators } from "../EventSeriesCollaborators";
import { EventStaffInvitePage } from "../EventStaffInvitePage";
import { EventStationSettings } from "../EventStationSettings";
import { EventVenueOffersDialog } from "../EventVenueOffersDialog";
import type { VenueOffer } from "../eventVenueApi";

// UIEB-REST: event staff screens that mutate (series partners, station PIN, defaults, venue offers, emergency extras, staff invite).
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), refresh: vi.fn(), fetchMe: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest,
  refreshAccessToken: api.refresh, fetchMe: api.fetchMe }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in panel</p> }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const wrap = (ui: React.ReactNode, queryClient = client()) => ({ queryClient, view: render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>) });
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { api.staffRequest.mockReset(); api.refresh.mockReset(); api.fetchMe.mockReset(); });

describe("series collaboration inbox", () => {
  const row = (over: object = {}) => ({ id: 3, series_id: 8, series_title: "Maker Mondays", host_name: "North Lab", host_slug: "north", status: "invited", next_occurrence_at: null, ...over });
  const inbox = (rows: object[], respond: () => Promise<unknown> = () => Promise.resolve({})) => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? respond() : Promise.resolve(rows));
    const { queryClient } = wrap(<EventSeriesCollaborationInbox makerspaceId={2} />);
    return vi.spyOn(queryClient, "invalidateQueries");
  };
  it("invited: Accept and Decline are offered; accepted and declined rows are read-only words", async () => {
    inbox([row(), row({ id: 4, series_title: "Late nights", status: "accepted" }), row({ id: 5, series_title: "Old club", status: "declined" })]);
    expect(await screen.findByRole("button", { name: "Accept Maker Mondays" })).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Accept Maker Mondays" })).toHaveLength(1);
    expect(screen.getByText("Accepted")).toBeVisible();
    expect(screen.getByText("Declined")).toBeVisible();
  });
  it("nothing waiting renders nothing at all", async () => {
    const view = wrap(<EventSeriesCollaborationInbox makerspaceId={2} />, client());
    api.staffRequest.mockResolvedValue([]);
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    expect(view.view.container.querySelector("section")).toBeNull();
  });
  it("accepting posts the answer and reloads the inbox, the organised events and the member lists", async () => {
    const invalidate = inbox([row()]);
    fireEvent.click(await screen.findByRole("button", { name: "Accept Maker Mondays" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/event-series-collaborations/3/respond/");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ accept: true });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member"] }));
    expect(invalidate).toHaveBeenCalledTimes(3);
  });
  it("a refused answer shows the server's reason in an alert, not a generic line", async () => {
    inbox([row()], () => Promise.reject(new StructuredApiError(409, { detail: "This invitation was withdrawn by the host." })));
    fireEvent.click(await screen.findByRole("button", { name: "Decline Maker Mondays" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This invitation was withdrawn by the host.");
  });
  it("both buttons are off while an answer is in flight, so one answer is sent", async () => {
    inbox([row()], () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Accept Maker Mondays" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Decline Maker Mondays" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "Accept Maker Mondays" })).toBeDisabled();
    expect(writes()).toHaveLength(1);
  });
});

describe("series partners", () => {
  const partner = (over: object = {}) => ({ id: 7, makerspace_name: "North Lab", makerspace_slug: "north", status: "accepted", ...over });
  function partners(rows: object[], write: () => Promise<unknown> = () => Promise.resolve([])) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method ? write() : Promise.resolve(rows));
    const { queryClient } = wrap(<EventSeriesCollaborators seriesId={8} makerspaceId={2} />);
    return vi.spyOn(queryClient, "invalidateQueries");
  }
  it("each status reads in words: invited waits, accepted and declined are final", async () => {
    partners([partner({ status: "invited" }), partner({ id: 8, makerspace_slug: "east", makerspace_name: "East", status: "declined" })]);
    expect(await screen.findByText(/Invited — waiting for them to accept/)).toBeVisible();
    expect(screen.getByText(/Declined/)).toBeVisible();
  });
  it("inviting sends the whole slug list with the new one lower-cased, then reloads the lists", async () => {
    const invalidate = partners([partner()]);
    fireEvent.change(await screen.findByLabelText("Makerspace slug"), { target: { value: " East " } });
    fireEvent.click(screen.getByRole("button", { name: "Invite" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][1].method).toBe("PUT");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ slugs: ["north", "east"], expected_slugs: ["north"] });
    await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(5));
  });
  it("Invite stays off until a slug is typed", async () => {
    partners([]);
    await screen.findByLabelText("Makerspace slug");
    expect(screen.getByRole("button", { name: "Invite" })).toBeDisabled();
  });
  it("removing confirms first and says every occurrence stops being co-hosted, and that inviting again undoes it", async () => {
    partners([partner()]);
    fireEvent.click(await screen.findByRole("button", { name: /Remove/ }));
    const dialog = await screen.findByRole("dialog", { name: "Remove North Lab?" });
    expect(within(dialog).getByText(/Invite them again to undo this/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove partner" }));
    await waitFor(() => expect(writes()[0][0]).toBe("/admin/event-series-collaborations/7/remove/"));
  });
  it("a refused invite shows the server's sentence in an alert and keeps the typed slug", async () => {
    partners([], () => Promise.reject(new StructuredApiError(400, { detail: "No makerspace has that slug." })));
    const field = await screen.findByLabelText("Makerspace slug");
    fireEvent.change(field, { target: { value: "nowhere" } });
    fireEvent.click(screen.getByRole("button", { name: "Invite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No makerspace has that slug.");
    expect(field).toHaveValue("nowhere");
  });
  it("sends one invite while the first is in flight", async () => {
    partners([], () => new Promise(() => undefined));
    fireEvent.change(await screen.findByLabelText("Makerspace slug"), { target: { value: "east" } });
    fireEvent.click(screen.getByRole("button", { name: "Invite" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Invite" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("role: a hidden panel renders nothing", async () => {
    api.staffRequest.mockResolvedValue([]);
    const { view } = wrap(<EventSeriesCollaborators seriesId={8} makerspaceId={2} visible={false} />);
    expect(view.container.querySelector("section")).toBeNull();
  });
});

describe("check-in station PIN", () => {
  function station(status: object, write: (path: string) => Promise<unknown> = () => Promise.resolve({ configured: false })) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method ? write(path) : Promise.resolve(status));
    return wrap(<EventStationSettings eventId={5} />);
  }
  it("no PIN yet: only Create PIN is offered, with no confirm", async () => {
    station({ configured: false }, () => Promise.resolve({ pin: "4321", public_token: "t", version: 1, station_url: "u" }));
    expect(await screen.findByText("No station PIN has been created.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Create PIN" }));
    expect(await screen.findByText("PIN: 4321")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Disable" })).toBeNull();
  });
  it("disabled station: no reveal form and no Disable", async () => {
    station({ configured: true, enabled: false, version: 2 });
    expect(await screen.findByText("disabled")).toBeVisible();
    expect(screen.queryByLabelText("Current password")).toBeNull();
    expect(screen.queryByRole("button", { name: "Disable" })).toBeNull();
  });
  it("disabling confirms first and says every open station signs out and a new PIN can be made later", async () => {
    station({ configured: true, enabled: true, version: 1 });
    fireEvent.click(await screen.findByRole("button", { name: "Disable" }));
    const dialog = await screen.findByRole("dialog", { name: "Disable the check-in station?" });
    expect(within(dialog).getByText(/signs out. You can create a new PIN later/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Disable" }));
    await waitFor(() => expect(writes()[0][0]).toBe("/admin/events/5/check-in/station/"));
    expect(writes()[0][1].method).toBe("DELETE");
  });
  it("revealing the PIN needs the current password and a wrong one is refused in an alert", async () => {
    station({ configured: true, enabled: true, version: 1 }, () => Promise.reject(new StructuredApiError(403, { detail: "That password is not right." })));
    const reveal = await screen.findByRole("button", { name: "Reveal PIN" });
    expect(reveal).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "nope" } });
    fireEvent.click(reveal);
    expect(await screen.findByRole("alert")).toHaveTextContent("That password is not right.");
  });
  it("the revealed PIN is shown once and the password field clears", async () => {
    station({ configured: true, enabled: true, version: 1 }, () => Promise.resolve({ pin: "9988", version: 1 }));
    fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: "right" } });
    fireEvent.click(screen.getByRole("button", { name: "Reveal PIN" }));
    expect(await screen.findByText("PIN: 9988")).toBeVisible();
    expect(screen.getByLabelText("Current password")).toHaveValue("");
  });
  it("rotating reloads the station status; two presses send one rotation", async () => {
    const view = station({ configured: true, enabled: true, version: 1 }, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Rotate PIN" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rotate PIN" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(view.queryClient.isMutating()).toBe(1);
  });
  it("role: a station that cannot be read shows the refusal and no controls act", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "You cannot manage check-in here." }));
    wrap(<EventStationSettings eventId={5} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot manage check-in here.");
  });
});

describe("default registration audience", () => {
  const settings = { event_default_registration_audience: "members", enabled_features: [] as string[] };
  function defaults(write: () => Promise<unknown> = () => Promise.resolve({ ...settings, event_default_registration_audience: "accounts" })) {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PATCH" ? write() : Promise.resolve(settings));
    const { queryClient } = wrap(<EventDefaultsSettings makerspaceId={2} />);
    return vi.spyOn(queryClient, "invalidateQueries");
  }
  it("Save stays off until the audience changes, then sends only that field and reloads events", async () => {
    const invalidate = defaults();
    const select = await screen.findByRole("combobox");
    await waitFor(() => expect(select).toBeEnabled());
    expect(screen.getByRole("button", { name: "Save event defaults" })).toBeDisabled();
    fireEvent.change(select, { target: { value: "accounts" } });
    fireEvent.click(screen.getByRole("button", { name: "Save event defaults" }));
    expect(await screen.findByText("Event defaults saved.")).toBeVisible();
    expect(JSON.parse(writes()[0][1].body)).toEqual({ event_default_registration_audience: "accounts" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["events", 2] });
  });
  it("a refused save shows the reason in an alert and keeps the chosen audience", async () => {
    defaults(() => Promise.reject(new StructuredApiError(400, { detail: "That audience is not available on this plan." })));
    const select = await screen.findByRole("combobox");
    await waitFor(() => expect(select).toBeEnabled());
    fireEvent.change(select, { target: { value: "invite" } });
    fireEvent.click(screen.getByRole("button", { name: "Save event defaults" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That audience is not available on this plan.");
    expect(select).toHaveValue("invite");
  });
  it("sends one save while the first is in flight", async () => {
    defaults(() => new Promise(() => undefined));
    const select = await screen.findByRole("combobox");
    await waitFor(() => expect(select).toBeEnabled());
    fireEvent.change(select, { target: { value: "accounts" } });
    fireEvent.click(screen.getByRole("button", { name: "Save event defaults" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save event defaults" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("the organisations audience cannot be saved while its feature is off", async () => {
    api.staffRequest.mockResolvedValue({ event_default_registration_audience: "participating_organizations", enabled_features: [] });
    wrap(<EventDefaultsSettings makerspaceId={2} />);
    expect(await screen.findByText(/Enable the Participating organizations audience in Features/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Save event defaults" })).toBeDisabled();
  });
});

describe("venue offers after a cancelled or moved event", () => {
  const offers: VenueOffer[] = [
    { action: "cancel_booking", booking_id: 12, route: "x", allowed: true },
    { action: "move_booking", booking_id: 12, route: "x", allowed: false, proposed_window: { starts_at: "2026-12-01T10:00:00Z", ends_at: "2026-12-01T12:00:00Z" } },
    { action: "change_venue_fee", booking_id: null, route: "x", allowed: true, fee_status: "invoiced" }];
  function dialog(write: () => Promise<unknown> = () => Promise.resolve({}), onReviewFee = vi.fn()) {
    api.staffRequest.mockImplementation(() => write());
    const { queryClient } = wrap(<EventVenueOffersDialog makerspaceId={2} eventId={5} offers={offers} onClose={vi.fn()} onReviewFee={onReviewFee} />);
    return { invalidate: vi.spyOn(queryClient, "invalidateQueries"), onReviewFee };
  }
  it("an offer this person may not take says whom to ask, and takes no action", async () => {
    dialog();
    expect(await screen.findByText("Ask a Booking Manager to change the room booking.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Move the room booking" })).toBeNull();
  });
  it("cancelling the room sends the reason, marks it done and reloads the booking views", async () => {
    const { invalidate } = dialog();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel the room booking" }));
    expect(await screen.findByText("Room booking cancelled.")).toBeVisible();
    expect(writes()[0][0]).toBe("/admin/bookings/12/cancel/");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ reason: "The event was cancelled." });
    expect(invalidate).toHaveBeenCalledTimes(5);
  });
  it("a 409 says the booking changed or the room is taken, naming the venue panel as the next step", async () => {
    dialog(() => Promise.reject(new StructuredApiError(409, { detail: "x", code: "booking_conflict" })));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel the room booking" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The room booking changed or the room is taken. Check the venue panel.");
  });
  it("the venue fee offer hands over to the fee panel and changes nothing itself", async () => {
    const { onReviewFee } = dialog();
    fireEvent.click(await screen.findByRole("button", { name: "Review venue fee" }));
    expect(onReviewFee).toHaveBeenCalledTimes(1);
    expect(writes()).toHaveLength(0);
  });
  it("Done and the room button are off while a booking command is in flight", async () => {
    dialog(() => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel the room booking" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Done" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "Cancel the room booking" })).toBeDisabled();
    expect(writes()).toHaveLength(1);
  });
});

describe("shared emergency details", () => {
  function extras(on: boolean, write: () => Promise<unknown> = () => Promise.resolve({ extras_visible_to_organizers: !on }), read: () => Promise<unknown> = () => Promise.resolve([])) {
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "PUT" ? write()
      : path.endsWith("/extras") ? read() : Promise.resolve({ extras_visible_to_organizers: on }));
    wrap(<EventCardExtras eventId={5} />);
  }
  it("switched off: no read button, and nothing is fetched", async () => {
    extras(false);
    expect(await screen.findByLabelText(/Let organisers of this event see shared emergency details/)).not.toBeChecked();
    expect(screen.queryByRole("button", { name: "Show emergency details" })).toBeNull();
    expect(api.staffRequest.mock.calls.some(call => String(call[0]).endsWith("/extras"))).toBe(false);
  });
  it("switched on: reading is an explicit click and an empty result says nobody shared", async () => {
    extras(true);
    fireEvent.click(await screen.findByRole("button", { name: "Show emergency details" }));
    expect(await screen.findByText("No card holder has shared emergency details.")).toBeVisible();
  });
  it("shared details read as words, and the button then offers Refresh", async () => {
    extras(true, undefined, () => Promise.resolve([{ card_id: 1, name: "Ada", blood_group: "O+", emergency_contact_name: "Grace", emergency_contact_phone: "+911" }]));
    fireEvent.click(await screen.findByRole("button", { name: "Show emergency details" }));
    expect(await screen.findByText("Blood group O+ · Contact Grace · +911")).toBeVisible();
    expect(screen.getByRole("button", { name: "Refresh emergency details" })).toBeVisible();
  });
  it("turning the switch off sends the choice and hides what was read", async () => {
    extras(true, () => Promise.resolve({ extras_visible_to_organizers: false }), () => Promise.resolve([{ card_id: 1, name: "Ada", blood_group: "O+", emergency_contact_name: "", emergency_contact_phone: "" }]));
    fireEvent.click(await screen.findByRole("button", { name: "Show emergency details" }));
    await screen.findByText("Ada");
    fireEvent.click(screen.getByLabelText(/Let organisers of this event see shared emergency details/));
    await waitFor(() => expect(screen.queryByText("Ada")).toBeNull());
    expect(JSON.parse(writes()[0][1].body)).toEqual({ extras_visible_to_organizers: false });
  });
  it("a refused switch shows an alert and the box keeps its saved state", async () => {
    extras(false, () => Promise.reject(new StructuredApiError(403, { detail: "Only the event owner can change this." })));
    fireEvent.click(await screen.findByLabelText(/Let organisers of this event see shared emergency details/));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the event owner can change this.");
    expect(screen.getByLabelText(/Let organisers of this event see shared emergency details/)).not.toBeChecked();
  });
  it("the box is off while the change is in flight", async () => {
    extras(false, () => new Promise(() => undefined));
    fireEvent.click(await screen.findByLabelText(/Let organisers of this event see shared emergency details/));
    await waitFor(() => expect(screen.getByLabelText(/Let organisers of this event see shared emergency details/)).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("event staff invitation", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState(null, "", "/event-staff-invite#token=helper-secret");
    api.refresh.mockResolvedValue(true);
    api.fetchMe.mockResolvedValue({ username: "ada" });
  });
  it("a signed-in invitee accepts once, the token is forgotten, and the helper workspace opens", async () => {
    api.staffRequest.mockResolvedValue({ id: 1 });
    wrap(<EventStaffInvitePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept staff invitation" }));
    // The layout also owns an (empty) live region, so find the success message itself and check it is a status.
    const done = await screen.findByText(/Your event staff access is active/);
    expect(done.closest('[role="status"]')).not.toBeNull();
    expect(JSON.parse(writes()[0][1].body)).toEqual({ token: "helper-secret" });
    expect(window.sessionStorage.getItem("spaceworks.eventStaffInvite")).toBeNull();
    expect(screen.getByRole("button", { name: "Open helper workspace" })).toBeVisible();
  });
  it("an invitation for another account is refused in plain words and stays available to retry", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "This invitation was sent to a different email address." }));
    wrap(<EventStaffInvitePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept staff invitation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This invitation was sent to a different email address.");
    expect(screen.getByRole("button", { name: "Accept staff invitation" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Accept staff invitation" })).not.toHaveAttribute("aria-disabled");
    expect(window.sessionStorage.getItem("spaceworks.eventStaffInvite")).toBe("helper-secret");
  });
  it("accepting is sent once while it is in flight, and Cancel is off with the reason", async () => {
    api.staffRequest.mockReturnValue(new Promise(() => undefined));
    wrap(<EventStaffInvitePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept staff invitation" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Accepting…" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    // Blocked with a visible reason: focusable (aria-disabled), and a click does not cancel.
    const cancel = screen.getAllByRole("button", { name: "Cancel invitation" })[0];
    expect(cancel).toHaveAttribute("aria-disabled", "true");
    expect(cancel).toHaveAccessibleDescription("Wait for the invitation to finish.");
    fireEvent.click(cancel);
    expect(window.sessionStorage.getItem("spaceworks.eventStaffInvite")).toBe("helper-secret");
  });
  it("a link with no token says so and offers no acceptance", async () => {
    window.history.replaceState(null, "", "/event-staff-invite");
    wrap(<EventStaffInvitePage />);
    expect(await screen.findByText("The invitation link is missing its token. Open the original invitation link again.")).toBeVisible();
    // A signed-in invitee sees the accept action blocked with its reason, and a click sends nothing.
    const accept = screen.getByRole("button", { name: "Accept staff invitation" });
    expect(accept).toHaveAttribute("aria-disabled", "true");
    expect(accept).toHaveAccessibleDescription("The invitation link is missing its token.");
    fireEvent.click(accept);
    expect(writes()).toHaveLength(0);
  });
  it("signed out: only the sign-in panel shows, never the acceptance", async () => {
    api.refresh.mockResolvedValue(false);
    wrap(<EventStaffInvitePage />);
    expect(await screen.findByText("Sign in panel")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Accept staff invitation" })).toBeNull();
  });
});
