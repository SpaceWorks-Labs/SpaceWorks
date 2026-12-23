// line-web-02 round 2, P5-F1, F4 and F10: the programme role page, the journey tabs and the help topics loader.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import fixture from "../../../../backend/tests/events/programme/contracts/fixtures/public-url-bootstrap-v3.json";
import { parseProgrammeContext } from "../../features/events/contracts/parsers";
import { availableJourneys } from "../../features/events/programme/EventProgrammePage";
import { ProgrammeRolePage } from "../../features/events/programme/ProgrammeRolePage";
import { TeamJourney } from "../../features/events/programme/TeamJourney";

const mocks = vi.hoisted(() => ({ member: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.member }));
vi.mock("../../features/events/contributions/RoleApplicationForm", () => ({ RoleApplicationForm: () => <form aria-label="Role application">Form</form> }));
vi.mock("../../features/events/hackathonAdmission/useTeams", () => ({ useTeams: () => ({ teams: {
  isPending: false, error: null, data: { results: [{ id: 1, name: "Team One", leader_member_id: 17 }] } } }) }));
vi.mock("../../features/events/contributions/HelpQueue", () => ({ HelpQueue: () => <p>Help queue</p> }));
vi.mock("../../features/events/contributions/HelpComposer", () => ({ HelpComposer: () => <p>Help composer</p> }));
vi.mock("../../features/events/programme/EventResumePanel", () => ({ EventResumePanel: () => null }));

beforeEach(() => { mocks.member.mockReset(); });
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const context = () => parseProgrammeContext(structuredClone(fixture.context));

it("P5-F1 shows the assigned-role explanation for a role application with no posting", async () => {
  mocks.member.mockResolvedValue({ id: 4, event_id: 8, posting_id: null, version: 1, state: "draft", allowed_actions: [] });
  render(<QueryClientProvider client={client()}><MemoryRouter>
    <ProgrammeRolePage scope={{ eventId: 8, makerspaceId: 3, accountId: 17 }} context={context()} applicationId={4} base="/programme" />
  </MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("The organizer assigned this role to you directly. There is no application to complete.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Back to Contribute" })).toHaveAttribute("href", "/programme/contribute");
  expect(screen.queryByRole("form", { name: "Role application" })).toBeNull();
  expect(screen.queryByRole("status", { name: "Loading your role application…" })).toBeNull();
});

it("P5-F4 offers no mentoring tabs on a hackathon event while hackathons are switched off", () => {
  const off = context();
  off.programme.kind = "hackathon"; off.programme.capabilities["events.hackathons"] = false; off.programme.capabilities["events.mentoring"] = true;
  const tabs = availableJourneys(off).map(row => row.suffix);
  expect(tabs).not.toContain("help");
  expect(tabs).not.toContain("office-hours");
  const ordinary = context();
  ordinary.programme.kind = "ordinary"; ordinary.programme.capabilities["events.mentoring"] = true;
  expect(availableJourneys(ordinary).map(row => row.suffix)).toEqual(expect.arrayContaining(["help", "office-hours"]));
});

it("P5-F10 shows a loader, not the empty-topics message, while help topics load", () => {
  mocks.member.mockReturnValue(new Promise(() => undefined));
  render(<QueryClientProvider client={client()}><MemoryRouter>
    <TeamJourney context={context()} scope={{ eventId: 8, makerspaceId: 3, accountId: 17 }} section="help" base="/programme" />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("status", { name: "Loading help topics…" })).toBeInTheDocument();
  expect(screen.queryByText("No help topics are available for this event.")).toBeNull();
  expect(screen.queryByText("Help composer")).toBeNull();
});
