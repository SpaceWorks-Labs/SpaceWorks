import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { TeamInvitationPage, takeInvitationFragment } from "../../events/hackathonAdmission/TeamInvitationPage";
import { CertificatePublicationControls } from "../eventCredentials/CertificatePublicationControls";
import { CredentialLostCardActions } from "../eventCredentials/CredentialLostCardActions";
import { GuestCsvButton } from "../eventRoster/GuestCsvButton";
import { ScoresExportButton } from "../hackathonJudging/ScoresExportButton";
import { StaffListContext } from "../StaffListContext";

// UIEB-EP: small event staff controls (certificate verification policy, lost QR, guest CSV, judging scores CSV) and
// the member's team invitation. Mocked at the request helpers.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, staffRequestBlob: api.staffRequestBlob, memberRequest: api.memberRequest }));

function client() { return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); }
const gate = () => { let finish: (value: unknown) => void = () => undefined; const promise = new Promise(resolve => { finish = resolve; }); return { promise, finish }; };
beforeEach(() => {
  for (const mock of Object.values(api)) mock.mockReset();
  URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn();
});

describe("certificate verification policy", () => {
  const show = () => render(<QueryClientProvider client={client()}><CertificatePublicationControls eventId={4} /></QueryClientProvider>);
  it("is locked until the policy has loaded, then applies the checked policy with the event version", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? { enabled: true, event_version: 6 } : { enabled: false, event_version: 5 }));
    show();
    const apply = screen.getByRole("button", { name: "Apply verification policy" });
    await waitFor(() => { expect(apply).toBeEnabled(); expect(apply).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(apply);
    fireEvent.click(screen.getByRole("button", { name: "Allow checking" }));
    expect(await screen.findByText("Verification policy saved.")).toBeVisible();
    const post = api.staffRequest.mock.calls.find(call => call[1]?.method === "POST")!;
    expect(JSON.parse(post[1].body)).toMatchObject({ expected_version: 5, enabled: true, certificate_ids: [] });
  });
  it("offers issued certificates by the recipient's name, never a box for numbers", async () => {
    api.staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("/issued/")
      ? { count: 1, next: null, previous: null, results: [{ id: 3, recipient_name: "Asha Rao", kind_title: "Certificate of attendance", award: "" }] } : { enabled: false, event_version: 5 }));
    show();
    const box = screen.getByLabelText(/Certificates already issued/);
    await waitFor(() => expect(box).toBeEnabled());
    fireEvent.focus(box);
    fireEvent.mouseDown(await screen.findByRole("option", { name: /Asha Rao/ }));
    expect(screen.getByRole("button", { name: /Remove Asha Rao/ })).toBeVisible();
  });
  it("a stale event version shows the version-conflict sentence and keeps the choice", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "The event changed. Reload and try again.", code: "stale_version" })) : Promise.resolve({ enabled: false, event_version: 5 }));
    show();
    const apply = await screen.findByRole("button", { name: "Apply verification policy" });
    await waitFor(() => { expect(apply).toBeEnabled(); expect(apply).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(apply);
    fireEvent.click(screen.getByRole("button", { name: "Allow checking" }));
    expect(await screen.findByText(/Someone changed this while you were editing, so it was not saved/)).toBeVisible();
    expect(screen.getByRole("checkbox")).toBeChecked();
  });
  it("sends the policy once while it is in flight", async () => {
    const wait = gate();
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? wait.promise : Promise.resolve({ enabled: false, event_version: 5 }));
    show();
    const apply = await screen.findByRole("button", { name: "Apply verification policy" });
    await waitFor(() => { expect(apply).toBeEnabled(); expect(apply).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(apply);
    const stop = screen.getByRole("button", { name: "Stop checking" });
    fireEvent.click(stop); fireEvent.click(stop);
    await waitFor(() => expect(apply).toBeDisabled());
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    wait.finish({ enabled: false, event_version: 6 });
  });
});

describe("lost or compromised QR", () => {
  const show = (version?: number) => { const c = client(); const spy = vi.spyOn(c, "invalidateQueries");
    render(<QueryClientProvider client={c}><CredentialLostCardActions eventId={4} registrationId={12} version={version} /></QueryClientProvider>); return spy; };
  it("without an event version both actions are off and say to reload first", () => {
    show(undefined);
    // Blocked with a visible reason: focusable (aria-disabled), and a click opens no confirmation.
    for (const name of ["Replace QR", "Disable QR"]) {
      const button = screen.getByRole("button", { name });
      expect(button).toHaveAttribute("aria-disabled", "true");
      expect(button).toHaveAccessibleDescription("Reload the event first.");
      fireEvent.click(button);
    }
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("replace confirms first, sends the version and reloads the event", async () => {
    api.staffRequest.mockResolvedValue({ id: 12, event_id: 4, version: 8, state: "applied" });
    const spy = show(7);
    fireEvent.click(screen.getByRole("button", { name: "Replace QR" }));
    expect(api.staffRequest).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog", { name: "Replace this guest's QR?" })).getByRole("button", { name: "Replace QR" }));
    expect(await screen.findByText("New QR issued.")).toBeVisible();
    expect(api.staffRequest.mock.calls[0][0]).toBe("/admin/events/4/registrations/12/credential/rotate/");
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ expected_version: 7 });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("disable confirms first and uses the revoke route", async () => {
    api.staffRequest.mockResolvedValue({ id: 12, event_id: 4, version: 8, state: "applied" });
    show(7);
    fireEvent.click(screen.getByRole("button", { name: "Disable QR" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Disable this guest's QR?" })).getByRole("button", { name: "Disable QR" }));
    expect(await screen.findByText("QR disabled.")).toBeVisible();
    expect(api.staffRequest.mock.calls[0][0]).toBe("/admin/events/4/registrations/12/credential/revoke/");
  });
  it("a stale event shows a plain sentence and still reloads the event so the next try has the new version", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The event changed.", code: "stale_version" }));
    const spy = show(7);
    fireEvent.click(screen.getByRole("button", { name: "Replace QR" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Replace this guest's QR?" })).getByRole("button", { name: "Replace QR" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Someone changed this while you were editing/);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
});

describe("guest list and scores CSV", () => {
  const guests = (features: string[]) => render(<QueryClientProvider client={client()}><StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, enabled_features: features } }}>
    <GuestCsvButton eventId={4} status="registered" q="asha" /></StaffListContext.Provider></QueryClientProvider>);
  it("without the saved-views switch the guest export is not offered", () => {
    guests([]);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("with it, the export carries the roster's filters and says it is a filtered list", async () => {
    api.staffRequestBlob.mockResolvedValue(new Blob(["x"]));
    guests(["events.saved_views"]);
    fireEvent.click(screen.getByRole("button", { name: "Download these guests (CSV)" }));
    await waitFor(() => expect(api.staffRequestBlob).toHaveBeenCalledWith("/admin/events/4/lists/guests/export/?status=registered&q=asha"));
  });
  it("sends one guest export while preparing", async () => {
    const wait = gate();
    api.staffRequestBlob.mockReturnValue(wait.promise);
    guests(["events.saved_views"]);
    fireEvent.click(screen.getByRole("button", { name: "Download these guests (CSV)" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Preparing guest list/ })).toBeDisabled());
    expect(api.staffRequestBlob).toHaveBeenCalledTimes(1);
    api.staffRequestBlob.mockReset();
    wait.finish(undefined);
    await waitFor(() => { expect(screen.getByRole("button", { name: "Download these guests (CSV)" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Download these guests (CSV)" })).not.toHaveAttribute("aria-disabled"); });
  });
  it("the scores export offers a round choice only when there is more than one scored round, and names it in the request", async () => {
    api.staffRequestBlob.mockResolvedValue(new Blob(["x"]));
    const rounds = [{ id: 1, key: "r1", mode: "scored", state: "open" }, { id: 2, key: "r2", mode: "scored", state: "open" }, { id: 3, key: "pw", mode: "pairwise", state: "open" }] as never;
    render(<QueryClientProvider client={client()}><ScoresExportButton scope={{ makerspaceId: 2, eventId: 4, actorId: 9, context: "staff" }} rounds={rounds} /></QueryClientProvider>);
    expect(screen.queryByRole("option", { name: "pw" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Rounds in the export"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Download scores (CSV)" }));
    await waitFor(() => expect(api.staffRequestBlob).toHaveBeenCalledWith("/admin/events/4/judging/scores-export/?round=2"));
  });
  it("a refused scores export shows the server's sentence", async () => {
    api.staffRequestBlob.mockRejectedValue(new StructuredApiError(403, { detail: "Score export is switched off.", code: "forbidden" }));
    render(<QueryClientProvider client={client()}><ScoresExportButton scope={{ makerspaceId: 2, eventId: 4, actorId: 9, context: "staff" }} rounds={[]} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Download scores (CSV)" }));
    expect(await screen.findByText("Score export is switched off.")).toBeVisible();
  });
});

describe("team invitation", () => {
  const context = { routes: { member_base: "/api/v1/member/makerspaces/2/events/4" } } as never;
  const show = (token = "a".repeat(64), onJoined = vi.fn()) => { render(<MemoryRouter><QueryClientProvider client={client()}>
    <TeamInvitationPage context={context} teamId={7} teamVersion={3} token={token} onJoined={onJoined} /></QueryClientProvider></MemoryRouter>); return onJoined; };
  it("accepting needs the agreement tick and a token, then sends the team version and token and calls back", async () => {
    api.memberRequest.mockResolvedValue({});
    const onJoined = show();
    expect(screen.getByRole("button", { name: "Accept invitation" })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    await waitFor(() => expect(onJoined).toHaveBeenCalled());
    expect(api.memberRequest.mock.calls[0][0]).toBe("/member/makerspaces/2/events/4/teams/7/accept/");
    expect(JSON.parse(api.memberRequest.mock.calls[0][1].body)).toMatchObject({ expected_version: 3, token: "a".repeat(64) });
  });
  it("without a valid token nothing can be accepted", () => {
    show("");
    // An incomplete link offers no agreement and no acceptance at all; it says why.
    expect(screen.getByRole("alert")).toHaveTextContent("This invitation link is incomplete. Ask your team leader for a new link.");
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept invitation" })).not.toBeInTheDocument();
    expect(api.memberRequest).not.toHaveBeenCalled();
  });
  it("a refusal shows the server's sentence and does not call back", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This invitation was already used.", code: "invitation_used" }));
    const onJoined = show();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
    expect(await screen.findByText("This invitation was already used.")).toBeVisible();
    expect(onJoined).not.toHaveBeenCalled();
  });
  it("the invitation token leaves the address bar as soon as it is read", () => {
    const replace = vi.fn();
    expect(takeInvitationFragment({ hash: `#token=${"b".repeat(64)}`, pathname: "/m/lab/join", search: "?x=1" }, replace)).toBe("b".repeat(64));
    expect(replace).toHaveBeenCalledWith("/m/lab/join?x=1");
    expect(takeInvitationFragment({ hash: "#token=short", pathname: "/p", search: "" }, replace)).toBe("");
  });
});

describe("guest export failure", () => {
  it("a failed guest export says so in plain words, without the server's text", async () => {
    api.staffRequestBlob.mockRejectedValue(new Error("stack trace"));
    render(<QueryClientProvider client={client()}><StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, enabled_features: ["events.saved_views"] } }}>
      <GuestCsvButton eventId={4} /></StaffListContext.Provider></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Download guest list (CSV)" }));
    expect(await screen.findByText("Couldn't download the guest list. Try again.")).toBeVisible();
    expect(screen.queryByText("stack trace")).toBeNull();
  });
});
