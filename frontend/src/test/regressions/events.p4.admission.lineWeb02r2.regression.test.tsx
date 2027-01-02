// line-web-02 round 2, P4-F6, F12 and F17: review criteria guidance, damaged invitation links and the finder filter debounce.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApplicationReviewsPage } from "../../features/events/participation/ApplicationReviewsPage";
import { TeamFinderPage } from "../../features/events/hackathonAdmission/TeamFinderPage";
import { TeamInvitationPage } from "../../features/events/hackathonAdmission/TeamInvitationPage";

const mocks = vi.hoisted(() => ({ member: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.member }));
vi.mock("../../features/help/PageHelp", () => ({ PageHelp: () => null }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
beforeEach(() => { mocks.member.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

it("P4-F6 associates each criterion's guidance and the scale labels with its score group", async () => {
  mocks.member.mockImplementation(async (path: string) => String(path).includes("my-application-reviews")
    ? [{ id: 1, event_id: 7, event_title: "Workshop", name: "Review", assigned: 1, submitted: 0, guidance: "", blind: false,
      criteria: [{ key: "impact", label: "Impact", guidance: "Score real-world reach, not polish." }] }]
    : { assignments: [{ id: 2, state: "assigned", allowed_actions: ["submit"], scores: null,
      application: { id: 4, alias: "Applicant A", answers: [] } }] });
  render(<QueryClientProvider client={client()}><MemoryRouter><ApplicationReviewsPage /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open" }));
  const group = await screen.findByRole("group", { name: "Impact" });
  expect(screen.getByText("Score real-world reach, not polish.")).toBeVisible();
  expect(group).toHaveAccessibleDescription("Score from 1 (lowest) to 5 (highest). Score real-world reach, not polish.");
});

const context = { routes: { member_base: "/api/v1/member/makerspaces/2/events/3" }, makerspace: { id: 2 }, event: { id: 3 },
  programme: { finder_enabled: true } } as never;

it("P4-F12 explains an incomplete invitation link instead of showing a dead consent form", () => {
  render(<QueryClientProvider client={client()}><TeamInvitationPage context={context} teamId={4} teamVersion={1} token="" onJoined={vi.fn()} /></QueryClientProvider>);
  expect(screen.getByRole("alert")).toHaveTextContent("This invitation link is incomplete. Ask your team leader for a new link.");
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Accept invitation" })).toBeNull();
});
it("P4-F12 shows the consent controls for a complete link", () => {
  render(<QueryClientProvider client={client()}><TeamInvitationPage context={context} teamId={4} teamVersion={1} token={"a".repeat(64)} onJoined={vi.fn()} /></QueryClientProvider>);
  expect(screen.getByRole("checkbox", { name: "I want to join this team." })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("P4-F17 sends one finder request per 300 ms pause, not one per keystroke", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  mocks.member.mockImplementation(async (path: string) => String(path).includes("/team-finder/me/")
    ? { id: null, version: 0, opted_in: false, intro: "", skills: [] } : { count: 0, next: null, previous: null, results: [] });
  render(<QueryClientProvider client={client()}><MemoryRouter><TeamFinderPage context={context} accountId={1} /></MemoryRouter></QueryClientProvider>);
  const finderCalls = () => mocks.member.mock.calls.map(([path]) => String(path)).filter(path => path.includes("team-finder/?"));
  await waitFor(() => expect(finderCalls().length).toBe(1));
  const input = await screen.findByLabelText("Filter skills (separate with commas)");
  for (const value of ["r", "ro", "rob", "robo", "robot", "roboti", "robotic", "robotics"]) {
    fireEvent.change(input, { target: { value } });
    await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  }
  expect(finderCalls().length).toBe(1);
  await act(async () => { await vi.advanceTimersByTimeAsync(400); });
  await waitFor(() => expect(finderCalls().length).toBe(2));
  expect(finderCalls()[1]).toContain("skills=robotics");
});
