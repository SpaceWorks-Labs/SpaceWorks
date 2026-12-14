import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import type { AccountProfile } from "../../accountProfileTypes";
import { AchievementsEditor } from "../AchievementsEditor";
import { ProjectsFields } from "../ProjectsFields";
import { achievementsKey, importableKey, useAchievementMutations, useImportSubmission } from "../achievementsApi";
import { fieldError, ownProfileKey } from "../profileEditApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({
  ...await original<typeof import("../../../../lib/api")>(), memberRequest: request,
}));
vi.mock("../SectionToggle", () => ({ SectionToggle: () => null }));
vi.mock("../../../showcase/MyProjects", () => ({ MyProjects: () => null }));
const root = "/member/profile";
const path = root + "/achievements";
const draft = { title: "Built a bench", issuer: "Workshop", achieved_on: null, url: "", description: "", order: 0 };
const entry = { ...draft, id: 7 };
const profile = { achievements: { verified: [] } } as unknown as AccountProfile;
function fixture() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { invalidate, wrapper };
}
beforeEach(() => request.mockReset());

it("creates and edits a self-reported achievement and invalidates the editor and both profile views each time", async () => {
  request.mockResolvedValueOnce(entry).mockResolvedValueOnce({ ...entry, title: "Built another bench" });
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(useAchievementMutations, { wrapper });
  await act(async () => { await result.current.save.mutateAsync({ draft }); });
  const edited = { ...draft, title: "Built another bench" };
  await act(async () => { await result.current.save.mutateAsync({ id: 7, draft: edited }); });
  expect(request.mock.calls).toEqual([
    [path, { method: "POST", body: JSON.stringify(draft) }],
    [path + "/7", { method: "PATCH", body: JSON.stringify(edited) }],
  ]);
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: achievementsKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }],
    [{ queryKey: achievementsKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }],
  ]);
});

it("cancels deletion without writing and conceals a vanished achievement", async () => {
  request.mockResolvedValueOnce([entry]).mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Not found." }));
  const { invalidate, wrapper } = fixture();
  render(<AchievementsEditor profile={profile} />, { wrapper });
  const remove = await screen.findByRole("button", { name: "Delete Built a bench" });
  fireEvent.click(remove);
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription('"Built a bench" is removed from your profile.');
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[path]]);
  fireEvent.click(remove);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
  expect((await screen.findByRole("alert")).textContent).toBe("This item doesn't exist or you can't access it.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[path], [path + "/7", { method: "DELETE" }]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("posts a submission id, refreshes importable entries and leaves cache alone on duplicates", async () => {
  const refused = apiError(409, { code: "already_imported", detail: "This submission is already one of your projects." });
  request.mockResolvedValueOnce({ id: 11, title: "Made a jig" }).mockRejectedValueOnce(refused);
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(useImportSubmission, { wrapper });
  await act(async () => { await result.current.mutateAsync(9); });
  expect(invalidate.mock.calls).toEqual([[{ queryKey: importableKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }]]);
  invalidate.mockClear();
  await act(async () => { await expect(result.current.mutateAsync(9)).rejects.toMatchObject({ status: 409, code: "already_imported" }); });
  expect(fieldError(refused, "projects")).toBe("This submission is already one of your projects.");
  const importCall = [root + "/project-import", { method: "POST", body: '{"submission_id":9}' }];
  expect(request.mock.calls).toEqual([importCall, importCall]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("deletes an owned achievement and reloads the achievement and owner profile caches", async () => {
  request.mockResolvedValueOnce(undefined);
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(useAchievementMutations, { wrapper });
  await act(async () => { await result.current.remove.mutateAsync(7); });
  expect(request.mock.calls).toEqual([[path + "/7", { method: "DELETE" }]]);
  expect(invalidate.mock.calls).toEqual([[{ queryKey: achievementsKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }]]);
});

it("disables a pending project import and places its duplicate refusal on the import panel", async () => {
  let refuse!: (error: Error) => void;
  const detail = "This submission is already one of your projects.";
  const entry = { id: 9, title: "Made a jig", event_title: "Sample event", space_name: "Workshop", submitted_at: "2026-11-01T12:00:00Z", already_imported: false };
  request.mockResolvedValueOnce([entry]).mockReturnValueOnce(new Promise((_, reject) => { refuse = reject; }));
  const { wrapper, invalidate } = fixture();
  render(<ProjectsFields selfId={17} />, { wrapper });
  fireEvent.click(screen.getByRole("button", { name: "Import from my hackathon submissions" }));
  const submit = await screen.findByRole("button", { name: "Import Made a jig" });
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.click(submit);
  expect(request.mock.calls).toEqual([
    [root + "/project-import"], [root + "/project-import", { method: "POST", body: '{"submission_id":9}' }],
  ]);
  refuse(apiError(409, { code: "already_imported", detail }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});
