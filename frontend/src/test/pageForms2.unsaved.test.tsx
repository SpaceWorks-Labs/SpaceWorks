import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { CancelObligation } from "../features/finance/eventPayouts/CancelObligation";
import { PayeeReview } from "../features/finance/eventPayouts/PayeeReview";
import { PayoutHolds } from "../features/finance/eventPayouts/PayoutHolds";
import { payout as testPayout, scope as financeScope } from "../features/finance/eventPayouts/testData";
import { JobChangesPanel } from "../features/machine-jobs/JobChangesPanel";
import type { MemberJob } from "../features/machine-jobs/types";
import type { BookableSpace } from "../features/staff/bookingsApi";
import { EventRoomStep, emptyRoomChoice } from "../features/staff/EventRoomStep";
import { JudgingPanel } from "../features/staff/hackathonJudging/JudgingPanel";
import { ResultsPanel } from "../features/staff/hackathonJudging/ResultsPanel";
import { StaffBookingForm } from "../features/staff/StaffBookingForm";
import { StaffOrganizationBookingForm } from "../features/staff/StaffOrganizationBookingForm";
import { hasUnsavedWork } from "../lib/unsavedWork";

// leave-guard-r3 F3, second group. Untouched: no question. Typed: one. Put back, or sent: none again.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request, tenantMemberRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init),
  getAccessToken: () => null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../features/staff/StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null }));
vi.mock("../features/staff/BookingReadiness", () => ({ StaffBookingReadiness: () => null }));
vi.mock("../features/staff/hackathonJudging/DefinitionEditor", () => ({ DefinitionEditor: () => null }));
vi.mock("../features/staff/hackathonJudging/MentorShortlistBoard", () => ({ MentorShortlistBoard: () => null }));
vi.mock("../features/staff/hackathonJudging/ManagerExtras", () => ({ ManagerExtras: () => null }));

const reasons = { hold: ["fraud_check"], release_hold: ["cleared"], cancel: ["duplicate"], acknowledge_eligibility: ["reviewed"], verify_payee: ["checked"], request_payee_correction: ["wrong_account"] };
const owed = (allowed_actions: string[]) => ({ ...testPayout, allowed_actions, reason_codes: reasons }) as unknown as typeof testPayout;
const job = { id: 7, queue_id: 3, label: "needs_changes", changes_message: "Too big" } as unknown as MemberJob;
const space = { id: 4, makerspace_id: 2, kind: "meeting", approval_mode: "instant", custom_form: null } as unknown as BookableSpace;
const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: "x" };
const closedRound = { min_reviews: 3, normalization: "none", assigned: 10, submitted: 4, recused: 0, skipped: 0, estimated_judges: 5, minutes_per_view: 4, judging_minutes: 45,
  rows: [], closes_at: null, coverage_complete: false, version: 7, id: 3, key: "closed", mode: "weighted_1_5", state: "closed" };
const correction = { id: 9, event_id: 2, version: 3, state: "finalized", allowed_actions: ["correct"], aggregates: { rounds: [], awards: [] }, current_awards: [] };
function Room() {
  const [value, setValue] = useState({ ...emptyRoomChoice, mode: "request" as const, space_id: 6 } as typeof emptyRoomChoice);
  return <EventRoomStep makerspaceId={2} start="2030-01-01T10:00" end="2030-01-01T12:00" capacity={4} value={value} onChange={setValue} />;
}
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return { id: 30, version: 4, status: "confirmed" };
    if (path.endsWith("/choices/")) return [{ organization_id: 5, name: "Club", contacts: [{ member_id: 8, name: "Ada" }] }];
    if (path.includes("results/")) return correction;
    if (path.includes("judging-rounds")) return { count: 1, next: null, previous: null, judges: [], results: [closedRound] };
    if (path.includes("job-types") || path.includes("/types")) return [];
    return { count: 0, next: null, previous: null, results: [] };
  });
});
const mount = (tree: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);

const cases: [name: string, tree: React.ReactNode, label: string | RegExp][] = [
  ["a finance hold", <PayoutHolds key="1" scope={financeScope} payout={owed(["hold"])} />, "Finance explanation"],
  ["a cancelled obligation", <CancelObligation key="2" scope={financeScope} payout={owed(["cancel_unpaid"])} />, "Finance explanation"],
  ["a payee review", <PayeeReview key="3" scope={financeScope} payout={owed(["payee_verify", "payee_request_correction"])} />, "Correction explanation"],
  ["the answer to a job that needs changes", <JobChangesPanel key="4" job={job} slug="lab" onUpdated={vi.fn()} />, /^Your reply/],
  ["a booking for a member", <StaffBookingForm key="5" makerspaceId={2} space={space} initialWindow={{ starts_at: "2030-01-01T10:00:00Z", ends_at: "2030-01-01T12:00:00Z" }} />, "Staff note"],
  ["a booking for an organization", <StaffOrganizationBookingForm key="6" makerspaceId={2} space={space} />, "Staff note"],
  ["the room of a new event", <Room key="7" />, "Note for the booking (optional)"],
  ["a coverage exception", <JudgingPanel key="8" scope={scope} fullManager />, /^Coverage exception reason/],
  ["a result correction", <ResultsPanel key="9" scope={scope} rounds={[]} />, "Correction reason"],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (_name, tree, label) => {
  mount(tree);
  const field = await screen.findByLabelText<HTMLTextAreaElement>(label);
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value: "A long text" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.change(field, { target: { value: "" } });
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("a hold that was recorded leaves an empty form and nothing to ask about", async () => {
  mount(<PayoutHolds scope={financeScope} payout={owed(["hold"])} />);
  fireEvent.change(screen.getByLabelText("Hold reason code"), { target: { value: "fraud_check" } });
  fireEvent.change(screen.getByLabelText("Finance explanation"), { target: { value: "Checking the bank." } });
  fireEvent.click(screen.getByRole("checkbox"));
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Place hold" }));
  await waitFor(() => expect(screen.getByLabelText("Finance explanation")).toHaveValue(""));
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(hasUnsavedWork()).toBe(false);
});

it("an added award is unsaved work of the results, taken away again it is not", async () => {
  mount(<ResultsPanel scope={scope} rounds={[]} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add award" }));
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Remove award 1" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
