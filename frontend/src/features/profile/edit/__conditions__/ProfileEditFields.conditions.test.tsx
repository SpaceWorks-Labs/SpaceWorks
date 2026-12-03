import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { memberRequest } from "../../../../lib/api";
import { apiError } from "../../../../lib/api/errors";
import type { AccountProfile } from "../../accountProfileTypes";
import { AchievementsEditor } from "../AchievementsEditor";
import { TimelineEntryForm } from "../TimelineEntryForm";

const { request } = vi.hoisted(() => ({ request: vi.fn<typeof memberRequest>() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<object>(), memberRequest: request }));
beforeEach(() => { request.mockReset(); });
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const profile: AccountProfile = {
  audience: "owner", handle: null, account_id: 1, display_name: "Maker", avatar_url: null, headline: "", institution: "",
  shown: { status: true, about: true, experience: true, education: true, achievements: true, projects: true, skills: true,
    links: true, interests: true, events: true, spaces: true, certifications: true },
  status: null, bio: "", timeline: [], education: [], skills: [], domains: [], links: [], interests: [], languages: [], projects: [],
  achievements: { verified: [], self_reported: [] }, events_attended: null, certifications: [], spaces: [], organizations: [],
};

it("places an achievement validation response on Date and retains the draft", async () => {
  request.mockImplementation(async (path, init) => {
    if (path === "/member/profile/achievements" && init?.method === "POST") {
      throw apiError(400, { achieved_on: ["The date cannot be in the future."] });
    }
    if (path === "/member/profile" && !init) return profile;
    if (path === "/member/profile/achievements" && !init) return [];
    throw new Error(`Unexpected request: ${path}`);
  });
  const cache = client();
  render(<QueryClientProvider client={cache}><AchievementsEditor profile={profile} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Add an achievement" }));
  const dialog = screen.getByRole("dialog");
  const title = within(dialog).getByRole("textbox", { name: "Title" });
  fireEvent.change(title, { target: { value: "Metalwork award" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await within(dialog).findByText("The date cannot be in the future.")).toBeVisible();
  expect(within(dialog).getByLabelText("Date")).toHaveAccessibleDescription("The date cannot be in the future.");
  expect(title).toHaveValue("Metalwork award");
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument();
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([["/member/profile/achievements", {
    method: "POST", body: JSON.stringify({ title: "Metalwork award", issuer: "", achieved_on: null, url: "", description: "", order: 0 }),
  }]]);
});

it("places a server date refusal on the timeline end field", () => {
  const end = "End must be on or after start.";
  const refusal = apiError(400, { end: [end], non_field_errors: ["This entry could not be saved."] });
  render(<TimelineEntryForm kind="experience" pending={false} error={refusal} onCancel={vi.fn()} onSave={vi.fn()} />);
  expect(refusal).toMatchObject({ status: 400, code: undefined });
  expect(screen.getByLabelText("End date")).toHaveAccessibleDescription("Leave empty if it's ongoing. " + end);
  expect(screen.getByRole("alert")).toHaveTextContent(/^This entry could not be saved\.$/);
  expect(screen.getAllByText(end)).toHaveLength(1);
});
