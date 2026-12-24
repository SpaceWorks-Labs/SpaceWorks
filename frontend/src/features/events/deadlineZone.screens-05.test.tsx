// screens-05 F14: a deadline is read on the event's clock and names it, whatever zone the reader's device is in.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { ApplicationStatus } from "./hackathonAdmission/ApplicationStatus";
import type { Application } from "./hackathonAdmission/types";
import { AttendanceReplyPage } from "./participation/AttendanceReplyPage";
import { StageForms } from "./stagedForms/StageForms";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest }));
vi.mock("../../lib/charges", () => ({ useChargesOn: () => false }));
vi.mock("./hackathonAdmission/AnswerDateReview", () => ({ AnswerDateReview: () => null }));
vi.mock("./hackathonAdmission/HostConsentRepair", () => ({ HostConsentRepair: () => null }));

const DUE = "2026-12-01T18:30:00Z"; // midnight in Kolkata, still the evening before in UTC
const EVENT_CLOCK = /Dec 2, 2026, 12:00\sAM GMT\+5:30/;
const show = (ui: React.ReactElement, at = "/") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter></QueryClientProvider>);
beforeEach(() => { memberRequest.mockReset(); });

it("the reply deadline of an offered place, with a saved-details state in words (F25)", () => {
  show(<ApplicationStatus timeZone="Asia/Kolkata" pending={false} error={null} onAction={vi.fn()} onRepair={vi.fn()} onReapply={vi.fn()} onDateReview={vi.fn()}
    application={{ state: "offered", allowed_actions: [], admission: {}, rsvp_due_at: DUE,
      save_intent: { operation_id: "o", state: "conflict", status_url: "/s" } } as unknown as Application} />);
  expect(screen.getByText(EVENT_CLOCK)).toBeVisible();
  expect(screen.getByText(/Saved details: Needs your review\./)).toBeVisible();
});

it("the due time of a stage form", async () => {
  memberRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 1, stage_form_id: 2, title: "Final details", version: 1,
    state: "open", due_at: DUE, opens_at: "2026-11-01T00:00:00Z", timezone_name: "Asia/Kolkata", required: true, blocked_actions: [], response_id: 3 }] });
  show(<StageForms scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} onOpen={vi.fn()} />);
  expect(await screen.findByText(EVENT_CLOCK)).toBeVisible();
});

it("the start of the event a person is asked about", async () => {
  memberRequest.mockResolvedValue({ event_id: 5, event_title: "Build Weekend", starts_at: DUE, timezone_name: "Asia/Kolkata", registration_id: 3,
    answer: null, note: "", replied_at: null, effect: "", free_on_no: false });
  show(<Routes><Route path="/member/events/:eventId/attendance" element={<AttendanceReplyPage />} /></Routes>, "/member/events/5/attendance");
  expect(await screen.findByText(EVENT_CLOCK)).toBeVisible();
});
