// screens-08 S3: the profile form asks before unsaved text is left, and says when it is saved.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Link } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { AccountProfile } from "../accountProfileTypes";
import { GlobalProfileEditor } from "./GlobalProfileEditor";
import { guardedRouter } from "../../../test/guardedRouter";

const { patch, profile } = vi.hoisted(() => ({ patch: vi.fn(),
  profile: { account_id: 4, display_name: "Asha", headline: "Maker", bio: "", institution: "", status: "", status_note: "", domains: [], skills: [], links: [],
    interests: [], languages: [], timeline: [], achievements: [], github_username: "", avatar_url: null } }));
vi.mock("./profileEditApi", async original => {
  const { useMutation } = await import("@tanstack/react-query");
  return { ...await original<object>(), useOwnProfile: () => ({ data: profile as unknown as AccountProfile, isLoading: false, isError: false }),
    usePatchProfile: () => useMutation({ mutationFn: patch }) };
});
vi.mock("../accountPhoto/ProfilePhotoPanel", () => ({ ProfilePhotoPanel: () => null }));
vi.mock("../../staff/ImageUploader", () => ({ ImageUploader: () => null }));
vi.mock("./ProjectsFields", () => ({ ProjectsFields: () => null }));
vi.mock("./SkillsLinksFields", () => ({ SkillsLinksFields: () => null }));
vi.mock("./ActivityFields", () => ({ ActivityFields: () => null }));
vi.mock("./AchievementsEditor", () => ({ AchievementsEditor: () => null }));
vi.mock("./TimelineEditor", () => ({ TimelineEditor: () => null }));
vi.mock("./VisibilityPanel", () => ({ VisibilityPanel: () => null }));
afterEach(() => { vi.restoreAllMocks(); });

it("asks before unsaved text is left, then confirms the save", async () => {
  patch.mockResolvedValue({ ...profile, headline: "Robot maker" });
  const { router, ui } = guardedRouter(<><GlobalProfileEditor /><Link to="/elsewhere">Elsewhere</Link></>, ["/edit"]);
  render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
  fireEvent.change(screen.getByDisplayValue("Maker"), { target: { value: "Robot maker" } });
  fireEvent.click(screen.getByRole("link", { name: "Elsewhere" }));
  expect(await screen.findByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(router.state.location.pathname).toBe("/edit");
  fireEvent.click(screen.getByRole("button", { name: /Save/ }));
  expect(await screen.findByText("Profile saved.")).toBeVisible();
  fireEvent.click(screen.getByRole("link", { name: "Elsewhere" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/elsewhere"));
});
