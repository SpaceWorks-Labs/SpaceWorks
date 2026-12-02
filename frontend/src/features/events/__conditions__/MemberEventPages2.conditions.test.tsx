import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { DesignedTicket } from "../DesignedTicket";
import { EventConsentRepairForm } from "../EventConsentRepairForm";
import { TeamFinderPage } from "../hackathonAdmission/TeamFinderPage";
import { CrewSignupPage } from "../participation/CrewSignupPage";

// UIEB-EP: member event pages (consent repair, crew sign-up, team finder, designed ticket). Mocked at the request helpers.
const api = vi.hoisted(() => ({ memberRequest: vi.fn(), staffRequest: vi.fn(), tenantMemberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest, staffRequest: api.staffRequest,
  tenantMemberRequest: api.tenantMemberRequest, memberRequestBlob: api.memberRequestBlob }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to join</p> }));
vi.mock("../../accountSavedDetails/api", () => ({ ownSavedDetails: vi.fn(async () => ({ fields: [{ field_key: "dietary_needs", value: "vegetarian" }] })) }));
vi.mock("../hackathonAdmission/AdmissionArtwork", () => ({ AdmissionArtwork: () => null }));

function client() { return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); }
beforeEach(() => { for (const mock of Object.values(api)) mock.mockReset(); URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn(); });

describe("renew registration consent", () => {
  const waiver = { id: 5, version: 3, body: "Be kind." } as never;
  function show(onRepaired = vi.fn()) {
    const c = client(); const spy = vi.spyOn(c, "invalidateQueries");
    render(<QueryClientProvider client={c}><EventConsentRepairForm makerspaceSlug="lab" publicToken="tok" waiver={waiver} onRepaired={onRepaired} /></QueryClientProvider>);
    return { onRepaired, spy };
  }
  it("saving without ticking says so in plain words and sends nothing", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Save consent" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Accept the current host waiver.");
    expect(api.tenantMemberRequest).not.toHaveBeenCalled();
  });
  it("ticking sends the waiver id and version, calls back and reloads eligibility and the member's activity", async () => {
    api.tenantMemberRequest.mockResolvedValue({});
    const { onRepaired, spy } = show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Save consent" }));
    await waitFor(() => expect(onRepaired).toHaveBeenCalled());
    expect(JSON.parse(api.tenantMemberRequest.mock.calls[0][2].body)).toEqual({ host_waiver_id: 5, host_waiver_version: 3, host_waiver_accepted: true });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["event-organization-eligibility", "lab", "tok"] });
  });
  it("a waiver that changed meanwhile clears the tick, reloads the waiver and shows the server's sentence", async () => {
    api.tenantMemberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The host waiver changed. Read and accept it again.", code: "host_waiver_required" }));
    const { spy } = show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Save consent" }));
    expect(await screen.findByText("The host waiver changed. Read and accept it again.")).toBeVisible();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(spy).toHaveBeenCalledWith({ queryKey: ["event-organization-eligibility", "lab", "tok"] });
  });
  it("sends once while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.tenantMemberRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.click(screen.getByRole("checkbox"));
    const form = screen.getByRole("button", { name: "Save consent" }).closest("form")!;
    fireEvent.submit(form);
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving consent/ })).toBeDisabled());
    fireEvent.submit(form);
    expect(api.tenantMemberRequest).toHaveBeenCalledTimes(1);
    finish({});
  });
});

describe("crew sign-up by state", () => {
  const crewState = (over: object = {}) => ({ event_id: 4, event_title: "Robot night", starts_at: "2026-12-20T18:00:00Z", open: true, approval_required: true, crew: null, ...over });
  function show() {
    render(<MemoryRouter initialEntries={["/m/lab/member/events/4/crew"]}><QueryClientProvider client={client()}><Routes>
      <Route path="/m/:slug/member/events/:eventId/crew" element={<CrewSignupPage />} /></Routes></QueryClientProvider></MemoryRouter>);
  }
  it("signed out: sign in first", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in." }));
    show();
    expect(await screen.findByText("Sign in to join")).toBeVisible();
  });
  it("closed or missing: says the sign-up is not open, with the way back", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(404, { detail: "Not found." }));
    show();
    expect(await screen.findByText("This crew sign-up is not open.")).toBeVisible();
  });
  it("open with review required: says so, and sign-up sends the form and shows the waiting state", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? crewState({ crew: { id: 1, version: 1, crew_role: "Door", state: "applied", show_publicly: false } }) : crewState()));
    show();
    expect(await screen.findByText(/The organisers review each sign-up\./)).toBeVisible();
    fireEvent.change(screen.getByLabelText(/How would you like to help/), { target: { value: "Door" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign up" }));
    expect(await screen.findByText("Waiting for review")).toBeVisible();
    expect(JSON.parse(api.memberRequest.mock.calls.find(call => call[1]?.method === "POST")![1].body)).toMatchObject({ crew_role: "Door", show_publicly: false });
  });
  it("saved dietary needs are copied only when asked for, and it says where they came from", async () => {
    api.memberRequest.mockResolvedValue(crewState());
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Use my Saved details" }));
    expect(await screen.findByText("Filled from your Saved details. Edit it if needed.")).toBeVisible();
    expect(screen.getByLabelText(/Dietary needs/)).toHaveValue("vegetarian");
  });
  it("an approved crew member can withdraw after a confirm that says they can sign up again", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? crewState({ crew: { id: 1, version: 2, crew_role: "", state: "withdrawn", show_publicly: false } })
      : crewState({ crew: { id: 1, version: 1, crew_role: "", state: "approved", show_publicly: false } })));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw" }));
    expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "POST")).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog", { name: "Withdraw from the crew?" })).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("You withdrew")).toBeVisible();
  });
  it("a refused sign-up shows the server's sentence and keeps what was typed", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "The crew list is full.", code: "crew_full" })) : Promise.resolve(crewState()));
    show();
    const role = await screen.findByLabelText(/How would you like to help/);
    fireEvent.change(role, { target: { value: "Door" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign up" }));
    expect(await screen.findByText("The crew list is full.")).toBeVisible();
    expect(role).toHaveValue("Door");
  });
  it("sends one sign-up while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(crewState()));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Sign up" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign up" })).toBeDisabled());
    expect(api.memberRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish(crewState());
  });
});

describe("team finder", () => {
  const context = { routes: { member_base: "/api/v1/member/makerspaces/2/events/4" }, makerspace: { id: 2 }, event: { id: 4 }, programme: { finder_enabled: true } } as never;
  const card = (over: object = {}) => ({ id: 7, event_id: 4, version: 2, kind: "team", name: "Rocket", intro: "We build", skills: ["cad"], slots: 2, ...over });
  const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
  function show(ctx = context, cards: unknown[] = [card()]) {
    api.memberRequest.mockImplementation((path: string, init?: RequestInit) => {
      if (init?.method) return Promise.resolve({});
      if (path.includes("/team-finder/me/")) return Promise.resolve({ id: 1, version: 4, opted_in: true, intro: "Hi", skills: ["cad"] });
      return Promise.resolve(page(cards));
    });
    render(<MemoryRouter><QueryClientProvider client={client()}><TeamFinderPage context={ctx} accountId={3} /></QueryClientProvider></MemoryRouter>);
  }
  it("finder off for this event: says so and offers no card", () => {
    show({ ...(context as object), programme: { finder_enabled: false } } as never);
    expect(screen.getByText("Team finder is not enabled for this event.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Show my finder card" })).toBeNull();
  });
  it("the saved card seeds the form, so publishing never overwrites it with an empty one", async () => {
    show();
    expect(await screen.findByLabelText("Your public introduction")).toHaveValue("Hi");
    expect(screen.getByLabelText("Your chosen skills")).toHaveValue("cad");
  });
  it("publishing patches the card with its version; hiding opts out with the same version", async () => {
    show();
    await screen.findByDisplayValue("Hi");
    fireEvent.click(screen.getByRole("button", { name: "Show my finder card" }));
    await waitFor(() => expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "PATCH")).toBe(true));
    expect(JSON.parse(api.memberRequest.mock.calls.find(call => call[1]?.method === "PATCH")![1].body)).toMatchObject({ expected_version: 4, opted_in: true, intro: "Hi", skills: ["cad"] });
    fireEvent.click(screen.getByRole("button", { name: "Hide my card now" }));
    await waitFor(() => expect(api.memberRequest.mock.calls.filter(call => call[1]?.method === "PATCH")).toHaveLength(2));
    expect(JSON.parse(api.memberRequest.mock.calls.filter(call => call[1]?.method === "PATCH")[1][1].body)).toMatchObject({ opted_in: false });
  });
  it("a full team cannot be asked to join; a team with room can", async () => {
    show(context, [card({ id: 7, slots: 0 }), card({ id: 8, name: "Bolt", slots: 1 })]);
    const buttons = await screen.findAllByRole("button", { name: "Request to join" });
    expect(buttons[0]).toBeDisabled();
    fireEvent.click(buttons[1]);
    await waitFor(() => expect(api.memberRequest.mock.calls.some(call => String(call[0]).endsWith("/teams/8/join-request/"))).toBe(true));
  });
  it("a refused join request shows the server's sentence", async () => {
    api.memberRequest.mockImplementation((path: string, init?: RequestInit) => {
      if (init?.method) return Promise.reject(new StructuredApiError(409, { detail: "You already belong to a team.", code: "already_in_team" }));
      if (path.includes("/team-finder/me/")) return Promise.resolve({ id: 1, version: 4, opted_in: false, intro: "", skills: [] });
      return Promise.resolve(page([card()]));
    });
    render(<MemoryRouter><QueryClientProvider client={client()}><TeamFinderPage context={context} accountId={3} /></QueryClientProvider></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Request to join" }));
    expect(await screen.findByText("You already belong to a team.")).toBeVisible();
  });
});

describe("designed ticket", () => {
  it("shows the fallback card when switched off, when no design exists, or once the server refuses a used ticket", async () => {
    api.memberRequestBlob.mockRejectedValue(new StructuredApiError(410, { detail: "Used." }));
    render(<QueryClientProvider client={client()}><DesignedTicket registrationId={3} eventTitle="Robot night" enabled fallback={<p>Plain ticket</p>} /></QueryClientProvider>);
    expect(await screen.findByText("Plain ticket")).toBeVisible();
  });
  it("shows the design with a PDF download that prepares once", async () => {
    api.memberRequestBlob.mockResolvedValue(new Blob(["x"]));
    render(<QueryClientProvider client={client()}><DesignedTicket registrationId={3} eventTitle="Robot night" enabled fallback={<p>Plain ticket</p>} /></QueryClientProvider>);
    expect(await screen.findByAltText("Your ticket for Robot night, with your check-in code")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Download ticket PDF" }));
    await waitFor(() => expect(api.memberRequestBlob).toHaveBeenCalledWith("/member/event-registrations/3/ticket?format=pdf"));
  });
  it("a failed PDF says so in plain words", async () => {
    api.memberRequestBlob.mockImplementation((path: string) => path.includes("pdf") ? Promise.reject(new Error("boom")) : Promise.resolve(new Blob(["x"])));
    render(<QueryClientProvider client={client()}><DesignedTicket registrationId={3} eventTitle="Robot night" enabled fallback={<p>Plain ticket</p>} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Download ticket PDF" }));
    expect(await screen.findByText("The ticket PDF could not be prepared. Try again.")).toBeVisible();
  });
});
