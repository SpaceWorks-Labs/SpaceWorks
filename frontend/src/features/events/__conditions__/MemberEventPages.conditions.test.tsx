import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { AttendanceReplyPage } from "../participation/AttendanceReplyPage";
import { EventResumePanel, resumeStateLabel } from "../programme/EventResumePanel";

// UIEB-EP: the member's own event pages (attendance reply, event résumé). Mocked at `memberRequest`.
const api = vi.hoisted(() => ({ memberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest, memberRequestBlob: api.memberRequestBlob }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to answer</p> }));
vi.mock("../hackathonGallery/ResumeSharing", () => ({ ResumeSharing: () => null }));
vi.mock("../../accountSavedDetails/api", () => ({ ownSavedDetails: vi.fn(async () => ({ fields: [] })) }));

function client() { return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); }
beforeEach(() => { api.memberRequest.mockReset(); api.memberRequestBlob.mockReset(); });

const own = (over: object = {}) => ({ event_id: 4, event_title: "Robot night", starts_at: "2026-12-20T18:00:00Z", registration_id: 3, answer: null, note: "", replied_at: null, effect: "none", free_on_no: true, ...over });
function attendance() {
  render(<MemoryRouter initialEntries={["/m/lab/member/events/4/attendance"]}><QueryClientProvider client={client()}><Routes>
    <Route path="/m/:slug/member/events/:eventId/attendance" element={<AttendanceReplyPage />} /></Routes></QueryClientProvider></MemoryRouter>);
}
const confirmNo = () => { fireEvent.click(screen.getByRole("button", { name: "No, I can't come" })); return screen.getByRole("dialog", { name: "Give up your place?" }); };

describe("still-coming reply by state", () => {
  it("a signed-out reader signs in first", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in." }));
    attendance();
    expect(await screen.findByText("Sign in to answer")).toBeVisible();
  });
  it("not registered: the page is not available, with the way back", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(404, { detail: "Not found." }));
    attendance();
    expect(await screen.findByText("This page is not available.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Back to your account" })).toBeVisible();
  });
  it("yes sends the answer and the note, and shows what was answered", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? own({ answer: "yes" }) : own()));
    attendance();
    fireEvent.change(await screen.findByLabelText(/A note for the organisers/), { target: { value: "Running late" } });
    fireEvent.click(screen.getByRole("button", { name: "Yes, I'm coming" }));
    expect(await screen.findByText("You answered: still coming.")).toBeVisible();
    expect(JSON.parse(api.memberRequest.mock.calls.find(call => call[1]?.method === "POST")![1].body)).toEqual({ answer: "yes", note: "Running late" });
  });
  it("no, when the place goes to the waitlist, confirms first and sends nothing before that", async () => {
    api.memberRequest.mockResolvedValue(own());
    attendance();
    await screen.findByText("Are you still coming?");
    const dialog = confirmNo();
    expect(within(dialog).getByText(/You cannot take this answer back/)).toBeVisible();
    expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "POST")).toBe(false);
  });
  it("no, when nothing is lost, answers straight away", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? own({ answer: "no", free_on_no: false }) : own({ free_on_no: false })));
    attendance();
    await screen.findByText("Are you still coming?");
    fireEvent.click(screen.getByRole("button", { name: "No, I can't come" }));
    expect(await screen.findByText("You answered: not coming.")).toBeVisible();
  });
  it("a settled reply shows what happened and offers no further answer", async () => {
    api.memberRequest.mockResolvedValue(own({ answer: "no", effect: "released" }));
    attendance();
    expect(await screen.findByText("Your place was released for someone on the waitlist.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Yes, I'm coming" })).toBeNull();
  });
  it("a refusal on the confirmed No stays in the dialog and keeps the place", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "The event has already started.", code: "event_started" })) : Promise.resolve(own()));
    attendance();
    await screen.findByText("Are you still coming?");
    fireEvent.click(within(confirmNo()).getByRole("button", { name: "Yes, give up my place" }));
    expect((await screen.findAllByText("The event has already started.")).length).toBeGreaterThan(0);
    expect(screen.queryByText("You answered: not coming.")).toBeNull();
  });
  it("answers once while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(own()));
    attendance();
    fireEvent.click(await screen.findByRole("button", { name: "Yes, I'm coming" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Yes, I'm coming" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "No, I can't come" })).toBeDisabled();
    expect(api.memberRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish(own({ answer: "yes" }));
  });
});

describe("event résumé", () => {
  const scope = { accountId: 3, makerspaceId: 2, eventId: 4 };
  const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
  const row = (over: object = {}) => ({ asset_id: 11, filename: "cv.pdf", state: "ready", version: 2, allowed_actions: ["delete"], ...over });
  function show(results: unknown[]) {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method ? {} : page(results)));
    const c = client(); const spy = vi.spyOn(c, "invalidateQueries");
    render(<QueryClientProvider client={c}><EventResumePanel scope={scope} /></QueryClientProvider>);
    return spy;
  }
  it("file states are in plain words, never the raw state name", () => {
    expect(resumeStateLabel("validating")).toBe("Checking the file");
    expect(resumeStateLabel("ready")).toBe("Ready");
    expect(resumeStateLabel("something_new")).toBe("something new");
  });
  it("a ready file can be downloaded and deleted; a file still being checked cannot be downloaded", async () => {
    show([row(), row({ asset_id: 12, filename: "new.pdf", state: "validating", allowed_actions: [] })]);
    expect(await screen.findByText(/cv.pdf/)).toBeVisible();
    const downloads = screen.getAllByRole("button", { name: "Download my résumé" });
    expect(downloads[0]).toBeEnabled();
    expect(downloads[1]).toBeDisabled();
    expect(screen.getAllByRole("button", { name: "Delete event copy" })[1]).toBeDisabled();
  });
  it("delete confirms first, sends the version, and reloads the list", async () => {
    const spy = show([row()]);
    fireEvent.click(await screen.findByRole("button", { name: "Delete event copy" }));
    expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "DELETE")).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete this event's copy of your résumé?" })).getByRole("button", { name: "Delete event copy" }));
    await waitFor(() => expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "DELETE")).toBe(true));
    const call = api.memberRequest.mock.calls.find(item => item[1]?.method === "DELETE")!;
    expect(String(call[0])).toBe("/member/makerspaces/2/events/4/participant-resumes/11/");
    expect(JSON.parse(call[1].body)).toMatchObject({ expected_version: 2 });
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: ["event-resumes", 3, 2, 4] }));
  });
  it("a file that is not a PDF is refused with the reason and nothing is sent", async () => {
    show([]);
    await screen.findByText("Your event résumé");
    const input = document.querySelector("input[type=file]") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["x"], "cv.docx", { type: "application/msword" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload event résumé" }));
    expect(await screen.findByText("Choose a PDF résumé of at most 10 MiB.")).toBeVisible();
    expect(api.memberRequest.mock.calls.some(call => call[1]?.method === "POST")).toBe(false);
  });
  it("a refused delete shows the server's sentence and the file stays listed", async () => {
    api.memberRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "DELETE"
      ? Promise.reject(new StructuredApiError(409, { detail: "A sponsor already downloaded this copy.", code: "in_use" })) : Promise.resolve(page([row()])));
    render(<QueryClientProvider client={client()}><EventResumePanel scope={scope} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Delete event copy" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Delete this event's copy of your résumé?" })).getByRole("button", { name: "Delete event copy" }));
    expect(await screen.findByText("A sponsor already downloaded this copy.")).toBeVisible();
    expect(screen.getByText(/cv.pdf/)).toBeVisible();
  });
});
