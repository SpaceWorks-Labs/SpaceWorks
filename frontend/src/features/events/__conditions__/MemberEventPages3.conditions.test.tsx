import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { TenantProvider } from "../../../lib/tenant";
import { PhotoChoice } from "../eventPresentation/PhotoChoice";
import { MemberEventTicketPage } from "../MemberEventTicketPage";
import { SpeakerClaimPage } from "../SpeakerClaimPage";

// UIEB-REST: the member's own ticket page, the photo choice and the speaker claim, by state and refusal.
const mocks = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn(), tenant: vi.fn(), refresh: vi.fn(), save: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request, memberRequestBlob: mocks.blob, tenantPublicRequest: mocks.tenant, getAccessToken: () => "session",
  refreshAccessToken: mocks.refresh }));
vi.mock("../eventConfirmation", async () => ({ ...await vi.importActual<typeof import("../eventConfirmation")>("../eventConfirmation"), saveTicketBlob: mocks.save }));
vi.mock("../../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7 } } }) }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in panel</p> }));

const future = new Date(Date.now() + 7 * 86400000).toISOString();
const ticket = (over: object = {}) => ({ registration_id: 4, status: "registered", ticket_png_available: true, ticket_type_id: null,
  event: { id: 5, status: "published", title: "Workshop", description: "", starts_at: future, ends_at: future, location: "Lab", public_token: "pt", timezone_name: "UTC" }, ...over });
const queryClient = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

function showTicket(read: unknown, error?: StructuredApiError) {
  mocks.request.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ id: 19 })
    : path.endsWith("/ticket/") ? (error ? Promise.reject(error) : Promise.resolve(read))
    : path.includes("profile-photo-options") ? Promise.resolve({ options: [] }) : Promise.resolve({ version: 0, profile_id: null, print_photo_consent: false, public_card_scopes: [] }));
  mocks.tenant.mockResolvedValue({});
  render(<QueryClientProvider client={queryClient()}><MemoryRouter initialEntries={["/m/lab/member/events/4/ticket"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/events/:registrationId/ticket" element={<MemberEventTicketPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { mocks.request.mockReset(); mocks.blob.mockReset(); mocks.tenant.mockReset(); mocks.refresh.mockReset(); mocks.save.mockReset(); });

describe("member ticket page by registration state", () => {
  it("confirmed: the ticket can be downloaded, once, however often the button is pressed", async () => {
    let finish: (value: Blob) => void = () => undefined;
    mocks.blob.mockReturnValue(new Promise<Blob>(resolve => { finish = resolve; }));
    showTicket(ticket());
    const button = await screen.findByRole("button", { name: "Download ticket PNG" });
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByRole("button", { name: "Preparing ticket…" })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: "Preparing ticket…" }));
    // The on-page check-in QR (persona-fx-public F4) is its own read; count the PNG downloads only.
    const downloads = () => mocks.blob.mock.calls.filter(([path]) => String(path).endsWith("ticket.png"));
    expect(downloads()).toHaveLength(1);
    expect(String(downloads()[0][0])).toBe("/member/makerspaces/7/event-registrations/4/ticket.png");
    finish(new Blob(["x"]));
    await waitFor(() => expect(mocks.save).toHaveBeenCalledTimes(1));
  });
  it("not yet confirmed: no download, no check-in code, and the page says why", async () => {
    showTicket(ticket({ status: "pending_approval", ticket_png_available: false }));
    expect(await screen.findByText("A ticket download is available once your registration is confirmed.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Download ticket PNG" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Add to Google Calendar" })).toBeNull();
    expect(screen.getByText("Your check-in code appears once the makerspace confirms your place.")).toBeVisible();
  });
  it("a failed ticket download says so in an alert and keeps the button", async () => {
    mocks.blob.mockRejectedValue(new StructuredApiError(503, { detail: "The ticket renderer is busy." }));
    showTicket(ticket());
    fireEvent.click(await screen.findByRole("button", { name: "Download ticket PNG" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/busy|try again|unavailable/i);
    const retry = screen.getByRole("button", { name: "Download ticket PNG" });
    expect(retry).toBeEnabled();
    expect(retry).not.toHaveAttribute("aria-disabled");
  });
  it("a failed registration calendar download is a plain sentence", async () => {
    mocks.blob.mockRejectedValue(new StructuredApiError(500, { detail: "boom" }));
    showTicket(ticket());
    fireEvent.click(await screen.findByRole("button", { name: "Download registration calendar" }));
    expect(await screen.findByText("Could not download this calendar.")).toBeVisible();
  });
  it("a ticket that is not found says so and keeps the way back to all events", async () => {
    showTicket(null, new StructuredApiError(404, { detail: "No such registration." }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ticket not found.");
    expect(screen.getByRole("link", { name: "All events" })).toBeVisible();
  });
  it("a signed-out reader sees only the sign-in panel, never a ticket", async () => {
    showTicket(null, new StructuredApiError(401, { detail: "Sign in." }));
    expect(await screen.findByText("Sign in panel")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Download ticket PNG" })).toBeNull();
  });
});

describe("badge photo and public cards", () => {
  const options = { options: [{ profile_id: 31, membership_id: 11, makerspace_name: "Source Workshop", has_photo: true, public_eligible: true, source_revision: "r1" }] };
  const presentation = (over: object = {}) => ({ id: 1, version: 3, profile_id: null, print_photo_consent: false, public_card_scopes: [], ...over });
  function photos(save: (body: Record<string, unknown>) => Promise<unknown>) {
    mocks.request.mockImplementation((path: string, init?: RequestInit) => init?.method === "PATCH" ? save(JSON.parse(String(init.body)))
      : path.includes("profile-photo-options") ? Promise.resolve(options) : Promise.resolve(presentation()));
    const client = queryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const view = render(<QueryClientProvider client={client}><PhotoChoice makerspaceId={7} eventId={5} eventName="Workshop" /></QueryClientProvider>);
    const details = view.container.querySelector("details")!; details.open = true; fireEvent(details, new Event("toggle"));
    return invalidate;
  }
  const pick = async () => { await screen.findByRole("option", { name: /Source Workshop/ }); fireEvent.change(screen.getByLabelText("Profile source"), { target: { value: "31" } }); };

  it("Save is off until something changes, then sends the loaded version and reloads both queries", async () => {
    const invalidate = photos(() => Promise.resolve(presentation({ version: 4 })));
    await screen.findByRole("option", { name: /Source Workshop/ });
    expect(screen.getByRole("button", { name: "Save photo choices" })).toBeDisabled();
    await pick();
    fireEvent.click(screen.getByRole("button", { name: "Save photo choices" }));
    expect(await screen.findByText("Photo choices saved.")).toBeVisible();
    const patch = mocks.request.mock.calls.find(call => call[1]?.method === "PATCH")!;
    expect(JSON.parse(patch[1].body)).toMatchObject({ expected_version: 3, profile_id: 31 });
    expect(invalidate).toHaveBeenCalledTimes(2);
  });
  it("a stale version is refused in plain words and the choice the member made stays on screen", async () => {
    photos(() => Promise.reject(new StructuredApiError(409, { detail: "x", code: "stale_version" })));
    await pick();
    fireEvent.click(screen.getByRole("button", { name: "Save photo choices" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByLabelText("Profile source")).toHaveValue("31");
  });
  it("public card consent is only offered for a profile that is public-eligible", async () => {
    mocks.request.mockImplementation((path: string) => path.includes("profile-photo-options")
      ? Promise.resolve({ options: [{ ...options.options[0], public_eligible: false }] }) : Promise.resolve(presentation()));
    const view = render(<QueryClientProvider client={queryClient()}><PhotoChoice makerspaceId={7} eventId={5} eventName="Workshop" /></QueryClientProvider>);
    const details = view.container.querySelector("details")!; details.open = true; fireEvent(details, new Event("toggle"));
    await pick();
    expect(screen.getByLabelText(/team cards/)).toBeDisabled();
    expect(screen.getByLabelText(/printed badge/)).toBeEnabled();
  });
  it("saves once while the first save is in flight: the whole form is off", async () => {
    photos(() => new Promise(() => undefined));
    await pick();
    fireEvent.click(screen.getByRole("button", { name: "Save photo choices" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save photo choices" })).toBeDisabled());
    expect(mocks.request.mock.calls.filter(call => call[1]?.method === "PATCH")).toHaveLength(1);
  });
  it("role: the section reads only the member's own choices and never staff routes", async () => {
    photos(() => Promise.resolve(presentation()));
    await screen.findByRole("option", { name: /Source Workshop/ });
    expect(mocks.request.mock.calls.every(call => String(call[0]).startsWith("/member/"))).toBe(true);
  });
});

describe("speaker claim refusals", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState(null, "", "/m/lab/member/speaker-claim#token=speaker-secret");
    mocks.refresh.mockResolvedValue(true);
  });
  function claim(result: () => Promise<unknown>) {
    mocks.request.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ username: "ada" }) : result());
    const client = queryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/speaker-claim"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/speaker-claim" element={<SpeakerClaimPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    return invalidate;
  }
  it("an account that may not claim is told to contact the organizer and keeps the link", async () => {
    claim(() => Promise.reject(new StructuredApiError(403, { detail: "no" })));
    await screen.findByText("Signed in as ada.");
    fireEvent.click(screen.getByRole("button", { name: "Claim speaker invitation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This account can't claim speaker links right now. Contact the organizer.");
    expect(window.sessionStorage.getItem("spaceworks.speakerClaim")).toBe("speaker-secret");
  });
  it("a used or withdrawn link is refused in plain words and forgets the token", async () => {
    claim(() => Promise.reject(new StructuredApiError(404, { detail: "no" })));
    await screen.findByText("Signed in as ada.");
    fireEvent.click(screen.getByRole("button", { name: "Claim speaker invitation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This speaker link is no longer valid.");
    expect(window.sessionStorage.getItem("spaceworks.speakerClaim")).toBeNull();
  });
  it("a successful claim reloads the member's event history", async () => {
    const invalidate = claim(() => Promise.resolve({ speaker_id: 4, display_name: "Ada", event: { id: 2, title: "Talks", starts_at: future, ends_at: future } }));
    await screen.findByText("Signed in as ada.");
    fireEvent.click(screen.getByRole("button", { name: "Claim speaker invitation" }));
    await screen.findByRole("heading", { name: "You're listed as a speaker" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "event-history"] });
  });
  it("claims once while the first claim is in flight", async () => {
    claim(() => new Promise(() => undefined));
    await screen.findByText("Signed in as ada.");
    fireEvent.click(screen.getByRole("button", { name: "Claim speaker invitation" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Claiming…" })).toBeDisabled());
    expect(mocks.request.mock.calls.filter(call => call[0] === "/member/event-speaker-claims/")).toHaveLength(1);
  });
  it("signed out: the claim button is off and says to sign in first", async () => {
    mocks.refresh.mockResolvedValue(false);
    claim(() => Promise.resolve({}));
    expect(await screen.findByText("Sign in panel")).toBeVisible();
  });
});
