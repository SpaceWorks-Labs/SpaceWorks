import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";

// UIUX-AUDIT-1.0.0 (UX-A): the attendance and crew links arrive by email, so the reader is often signed
// out. A 401 used to read as "This page is not available."; it now asks them to sign in, then loads.
// Answering "No" when the place goes to the waitlist is irreversible, so it is confirmed first.
const { member } = vi.hoisted(() => ({ member: vi.fn() }));
vi.mock("../../../lib/api", () => ({ memberRequest: member }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) =>
  <button type="button" onClick={onAuthenticated}>Sign in (panel)</button> }));

import { AttendanceReplyPage } from "./AttendanceReplyPage";
import { CrewSignupPage } from "./CrewSignupPage";

const OWN = { event_id: 5, event_title: "Robot night", starts_at: "2026-12-01T18:00:00Z", registration_id: 9,
  answer: null, note: "", replied_at: null, effect: "none", free_on_no: true };
const CREW = { event_id: 5, event_title: "Robot night", starts_at: "2026-12-01T18:00:00Z", open: true, approval_required: false, crew: null };

function show(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/member/events/:eventId/attendance" element={<AttendanceReplyPage />} />
    <Route path="/member/events/:eventId/crew" element={<CrewSignupPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { member.mockReset(); });

describe.each([["attendance", OWN, "Are you still coming?"], ["crew", CREW, "Join the crew"]] as const)("signed-out %s link", (page, data, heading) => {
  it("asks to sign in, then shows the page", async () => {
    let signedIn = false;
    member.mockImplementation(() => signedIn ? Promise.resolve(data) : Promise.reject(new StructuredApiError(401, { detail: "Sign in." })));
    show(`/member/events/5/${page}`);
    const button = await screen.findByRole("button", { name: "Sign in (panel)" });
    expect(screen.queryByText("This page is not available.")).toBeNull();
    signedIn = true;
    fireEvent.click(button);
    expect(await screen.findByRole("heading", { name: heading })).toBeVisible();
  });
});

describe("answering No", () => {
  it("confirms before giving the place away, and can be kept", async () => {
    member.mockResolvedValue(OWN);
    show("/member/events/5/attendance");
    fireEvent.click(await screen.findByRole("button", { name: "No, I can't come" }));
    const dialog = screen.getByRole("dialog", { name: "Give up your place?" });
    expect(dialog).toHaveTextContent("You cannot take this answer back.");
    expect(member).toHaveBeenCalledTimes(1);
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep my place" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(member).toHaveBeenCalledTimes(1);
  });

  it("sends No once confirmed and shows the outcome", async () => {
    member.mockImplementation((_url: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { ...OWN, answer: "no", effect: "released" } : OWN));
    show("/member/events/5/attendance");
    fireEvent.click(await screen.findByRole("button", { name: "No, I can't come" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, give up my place" }));
    expect(await screen.findByText("Your place was released for someone on the waitlist.")).toBeVisible();
    expect(JSON.parse(String(member.mock.calls.at(-1)![1].body)).answer).toBe("no");
  });

  it("answers No straight away when the place is not given away", async () => {
    member.mockImplementation((_url: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { ...OWN, free_on_no: false, answer: "no" } : { ...OWN, free_on_no: false }));
    show("/member/events/5/attendance");
    fireEvent.click(await screen.findByRole("button", { name: "No, I can't come" }));
    expect(await screen.findByText("You answered: not coming.")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
