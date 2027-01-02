import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { CommunityPolicySettings } from "../community/settings/CommunityPolicySettings";
import { EventFeedbackPanel } from "./EventFeedbackPanel";
import { BulkCertificates } from "./eventCredentials/BulkCertificates";
import { ProgrammeOptionsPanel } from "./hackathonJudging/ProgrammeOptionsPanel";
import { MemberEmailOffNote } from "./MemberEmailOffNote";
import { RenewalDesk } from "./membershipLifecycle/RenewalDesk";
import { StageShortlistPanel } from "./submissionStages/StageShortlistPanel";
import { BLANK_RULES } from "./submissionStages/stageDraft";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

// Decision 2448: every screen that switches a member mail on, or sends one, says when e-mail is off.
// The judging round's reminder switch is covered in DefinitionEditor.test.tsx.
const MEMBERS = /E-mail to members is switched off in this space/;
const EVENTS = /E-mail about events is switched off in this space/;
let canChange = true;
const row = () => ({ id: 3, member_email: { members: "notifications", events: "notifications", can_change: canChange } });
const survey = { id: 5, title: "Pulse", thank_you_text: "", questions: [], certificate_enabled: false, is_open: false, answered_question_ids: [], response_count: 0 };
const empty = { count: 0, next: null, previous: null, results: [] };

beforeEach(() => {
  canChange = true;
  vi.mocked(staffRequest).mockReset().mockImplementation(async path => {
    const at = String(path);
    if (at.includes("community-policy")) return { minors_admitted: false, minors_minimum_age: 12, minor_ratio: 0, join_followup_enabled: false, join_followup_delay_hours: 24, currency: "eur" } as never;
    if (at.includes("programme-options")) return { version: 1 } as never;
    if (at.includes("/shortlist/")) return { stage_id: 7, label: "Shortlist", pending_triage: 0, candidates: 0, email_enabled: false, stage_entries: [], current: null, allowed_actions: [] } as never;
    if (at.includes("feedback")) return { survey } as never;
    if (at.includes("renewal")) return [] as never;
    return empty as never;
  });
});

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["staff", "makerspaces"], [row()]);
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/admin/events"]}>{ui}</MemoryRouter></QueryClientProvider>);
}
const scope = { makerspaceId: 3, eventId: 2, actorId: 1, context: "person" };

it.each([
  ["renewal reminders", <RenewalDesk makerspaceId={3} />, MEMBERS],
  ["join follow-up", <CommunityPolicySettings makerspaceId={3} flags={{ minors: false, volunteer: false, joinFunnel: true }} />, MEMBERS],
  ["programme mails", <ProgrammeOptionsPanel scope={scope} entryFees={false} paidTeams={false} />, EVENTS],
  ["shortlist result", <StageShortlistPanel eventId={2} makerspaceId={3} stage={{ ...BLANK_RULES, id: 7, position: 1, version: 1, name: "Idea", shortlist_after: true }} />, EVENTS],
  ["survey", <EventFeedbackPanel eventId={2} makerspaceId={3} canViewResponses={false} />, EVENTS],
  ["certificates", <BulkCertificates eventId={2} makerspaceId={3} />, EVENTS],
])("%s says that e-mail is off", async (_name, screenUnderTest, sentence) => {
  show(screenUnderTest);
  expect(await screen.findByText(sentence, {}, { timeout: 3000 })).toBeInTheDocument();
});

it("links to the setting for staff who may change it, with a full touch target on a phone", async () => {
  show(<MemberEmailOffNote makerspaceId={3} family="members" />);
  const link = await screen.findByRole("link", { name: "Open the e-mail setting" });
  expect(link.getAttribute("href")).toContain("notifications");
  expect(link.className).toContain("min-h-11");
});

it("gives no link to staff who may not change it", async () => {
  canChange = false;
  show(<MemberEmailOffNote makerspaceId={3} family="events" />);
  expect(await screen.findByText(/Someone who manages this space can switch it on/)).toBeInTheDocument();
  expect(screen.queryByRole("link")).toBeNull();
});

it("says nothing when e-mail is on", () => {
  const client = new QueryClient();
  client.setQueryData(["staff", "makerspaces"], [{ id: 3, member_email: { members: null, events: null, can_change: false } }]);
  render(<QueryClientProvider client={client}><MemberEmailOffNote makerspaceId={3} family="members" /></QueryClientProvider>);
  expect(screen.queryByRole("note")).toBeNull();
});
