import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { DepartureForm } from "../features/bookings/DepartureForm";
import { AttendanceReplyPage } from "../features/events/participation/AttendanceReplyPage";
import { CrewSignupPage } from "../features/events/participation/CrewSignupPage";
import { ProgrammeTeamsPanel } from "../features/staff/eventProgramme/ProgrammeTeamsPanel";
import { GalleryPublishPanel } from "../features/staff/hackathonJudging/GalleryPublishPanel";
import { LoanRepairsPanel } from "../features/staff/loanRepairs/LoanRepairsPanel";
import { MentorConflictForm } from "../features/staff/mentorDesk/MentorConflictForm";
import { MentorRoundsPanel } from "../features/staff/mentorDesk/MentorRoundsPanel";
import { ShiftEditor } from "../features/staff/mentorDesk/ShiftEditor";
import { VolunteerManager } from "../features/staff/mentorDesk/VolunteerManager";
import { hasUnsavedWork } from "../lib/unsavedWork";

// leave-guard-r3 F3, third group. Untouched: no question. Typed: one. Put back, or sent: none again.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request,
  getAccessToken: () => null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../features/staff/eventProgramme/sessionScope", async original => ({ ...await original<object>(), sessionScope: () => ["actor-17"] }));

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 };
const base = { event_id: 42, state: "open", version: 1, allowed_actions: [], created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z" };
const shift = { ...base, id: 5, posting_id: 1, kind: "volunteer_shift", starts_at: "2026-11-20T10:00:00Z", ends_at: "2026-11-20T12:00:00Z", task: "Front desk", zone: "", capacity: 4, available: 2, signup: null, mentor_card: null };
const signup = { ...base, id: 3, state: "approved", shift_id: 5, attendance: "verified", verified_minutes: 60, member_id: 31, member_name: "Asha", assignment_id: 8, allowed_actions: ["adjust-hours"] };
const round = { ...base, id: 5, state: "live", label: "Round one", closes_at: "2099-01-01T00:00:00Z", form_schema: {}, teams: [{ team_id: 22, team_alias: "Bench B", visit_state: "open", lease: null, prior_notes: [] }] };
const project = { id: 5, team_name: "Copper", title: "Sensor", state: "locked", version: 3, triage: "pending", allowed_actions: ["triage"], assets: [] };
const event = { event_title: "Fair", starts_at: "2030-01-01T10:00:00Z", timezone_name: "UTC" };
const gallery = { id: 4, version: 2, entries: [{ id: 6, snapshot_id: 101, title: "Kettle", hidden: false, version: 1 }] };
const page = (results: object[]) => ({ count: results.length, next: null, previous: null, results });
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && path.includes("/attendance/")) return { ...event, answer: "yes", effect: "none", place_held: true, free_on_no: false };
    if (init?.method === "POST") return { ...base, id: 1 };
    if (path.includes("/repairs")) return { request_id: 9, lines: [{ accountability_id: 31, product_name: "Drill", quantity: 1, asset_tag: "", remark: "", evidence_id: null, handed_off: false, issue: null }] };
    if (path.includes("/crew-signup/")) return { ...event, open: true, crew: null, approval_required: true };
    if (path.includes("/attendance/")) return { ...event, answer: null, effect: "none", place_held: true, free_on_no: false };
    if (path.includes("/gallery/")) return gallery;
    if (path.includes("/mentor-rounds/5/")) return round;
    if (path.includes("/shifts/5/")) return { ...shift, signups: [signup] };
    if (path.includes("/shifts/")) return page([shift]);
    if (path.includes("/submissions/")) return page([project]);
    return page([]);
  });
});
const mount = (tree: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter initialEntries={["/m/lab/events/42"]}><Routes><Route path="/m/:slug/events/:eventId" element={tree} /></Routes></MemoryRouter></QueryClientProvider>);

const cases: [name: string, tree: React.ReactNode, label: string | RegExp, press: string[]][] = [
  ["a mentor's visit", <MentorRoundsPanel key="1" scope={scope} roundId={5} sessionId="s" renderForm={() => null} />, /^Reason for a fresh-eyes/, ["Open visit"]],
  ["a note for repairs", <LoanRepairsPanel key="2" loan={{ id: 9, status: "returned", makerspace_id: 7 }} />, "Note for repairs (optional)", []],
  ["a shift", <ShiftEditor key="3" scope={scope} onSaved={vi.fn()} />, /^Required training/, []],
  ["corrected hours", <VolunteerManager key="4" scope={scope} />, "Correction reason", ["Shifts and hours", "View signups and hours"]],
  ["a check-out remark", <DepartureForm key="5" audience="member" onSubmit={vi.fn()} />, /^Remark/, []],
  ["a gallery change", <GalleryPublishPanel key="6" scope={{ makerspaceId: 1, eventId: 42, actorId: 3, context: "x" }} snapshots={[101]} names={new Map()} resultRevisionId={null} />, "Publication change reason", []],
  ["a team conflict", <MentorConflictForm key="7" scope={scope} assignmentId={8} />, "Private conflict reason", []],
  ["a project review", <ProgrammeTeamsPanel key="8" eventId={42} canTriage />, "Reason", []],
  ["a crew sign-up", <CrewSignupPage key="9" />, "Anything else the organisers should know", []],
  ["an attendance answer", <AttendanceReplyPage key="10" />, "A note for the organisers (optional)", []],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (_name, tree, label, press) => {
  mount(tree);
  for (const name of press) fireEvent.click(await screen.findByRole(name === "Shifts and hours" ? "tab" : "button", { name }));
  const field = await screen.findByLabelText<HTMLInputElement>(label);
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value: "A long text" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(field, { target: { value: "" } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("an answer that was sent is no unsaved work", async () => {
  mount(<AttendanceReplyPage />);
  fireEvent.change(await screen.findByLabelText("A note for the organisers (optional)"), { target: { value: "Late by an hour" } });
  fireEvent.click(screen.getByRole("button", { name: "Yes, I'm coming" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  expect(screen.getByLabelText("A note for the organisers (optional)")).toHaveValue("");
});

it("a gallery reason stays for the next change, but once sent it asks nothing", async () => {
  mount(<GalleryPublishPanel scope={{ makerspaceId: 1, eventId: 42, actorId: 3, context: "x" }} snapshots={[101]} names={new Map()} resultRevisionId={null} />);
  fireEvent.change(await screen.findByLabelText("Publication change reason"), { target: { value: "Team asked" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Hide entry" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  expect(screen.getByLabelText("Publication change reason")).toHaveValue("Team asked");
});
