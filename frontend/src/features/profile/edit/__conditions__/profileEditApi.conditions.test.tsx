import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { SectionToggle } from "../SectionToggle";
import { TimelineEditor } from "../TimelineEditor";
import { fieldError, ownProfileKey, timelineKey, useClaimHandle, usePatchProfile, useReleaseHandle, useTimelineMutations, type TimelineDraft } from "../profileEditApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({
  ...await original<typeof import("../../../../lib/api")>(), memberRequest: request,
}));
const root = "/member/profile";
const timeline: TimelineDraft = { kind: "experience", title: "Woodshop", organization: "Mill Club", start: "2024-01-01",
  end: null, location: "", description: "", order: 0 };
function fixture() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, invalidate, wrapper };
}
beforeEach(() => request.mockReset());

it("patches the exact profile fields and publishes the owner payload before invalidation", async () => {
  const changes = { headline: "Builder" };
  const payload = { ...changes, bio: "" };
  request.mockResolvedValueOnce(payload);
  const { client, invalidate, wrapper } = fixture();
  const { result } = renderHook(usePatchProfile, { wrapper });
  await act(async () => { await result.current.mutateAsync(changes); });
  expect(request.mock.calls).toEqual([[root, { method: "PATCH", body: JSON.stringify(changes) }]]);
  expect(client.getQueryData(ownProfileKey)).toEqual(payload);
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }]]);
});

it("guards a visibility write while pending and shows a personal-account refusal", async () => {
  let refuse!: (error: Error) => void;
  const detail = "This operation requires a personal account.";
  request.mockResolvedValueOnce({ toggles: { show_projects: true } })
    .mockReturnValueOnce(new Promise((_, reject) => { refuse = reject; }));
  const { invalidate, wrapper } = fixture();
  render(<SectionToggle section="projects" label="Show projects" />, { wrapper });
  const toggle = await screen.findByRole("switch", { name: "Show projects" });
  fireEvent.click(toggle);
  await screen.findByRole("switch", { name: /Saving/ });
  expect(toggle).toBeDisabled();
  refuse(apiError(403, { code: "member_account_required", detail }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(toggle).toBeChecked();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[root], [root, { method: "PATCH", body: '{"show_projects":false}' }]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("posts a handle claim and removes it through the same owner route", async () => {
  request.mockResolvedValueOnce({ handle: "maker", claimed_at: "", changed_at: "" }).mockResolvedValueOnce(undefined);
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(() => ({ claim: useClaimHandle(), release: useReleaseHandle() }), { wrapper });
  await act(async () => { await result.current.claim.mutateAsync("maker"); });
  await act(async () => { await result.current.release.mutateAsync(); });
  expect(request.mock.calls).toEqual([
    [root + "/handle", { method: "POST", body: '{"handle":"maker"}' }], [root + "/handle", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 2 }, () => [
    [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }],
    [{ queryKey: ["auth", "handle-required"] }], [{ queryKey: ["member", "account", "me"] }],
  ]).flat());
});

it("creates, edits and deletes a timeline entry and refreshes both dependent views", async () => {
  request.mockResolvedValueOnce({ ...timeline, id: 9 }).mockResolvedValueOnce({ ...timeline, id: 9 }).mockResolvedValueOnce(undefined);
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(useTimelineMutations, { wrapper });
  await act(async () => { await result.current.save.mutateAsync({ draft: timeline }); });
  await act(async () => { await result.current.save.mutateAsync({ id: 9, draft: timeline }); });
  await act(async () => { await result.current.remove.mutateAsync(9); });
  expect(request.mock.calls).toEqual([
    [root + "/timeline", { method: "POST", body: JSON.stringify(timeline) }],
    [root + "/timeline/9", { method: "PATCH", body: JSON.stringify(timeline) }],
    [root + "/timeline/9", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 3 }, () => [
    [{ queryKey: timelineKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["public-profile"] }],
  ]).flat());
});

it("preserves the typed timeline miss and passes canonical copy to the editor", async () => {
  request.mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Not found." }));
  const { invalidate, wrapper } = fixture();
  const { result } = renderHook(useTimelineMutations, { wrapper });
  await act(async () => {
    await expect(result.current.remove.mutateAsync(9)).rejects.toMatchObject({ status: 404, code: "not_found" });
  });
  await waitFor(() => expect(fieldError(result.current.remove.error, "detail")).toBe("This item doesn't exist or you can't access it."));
  expect(invalidate).not.toHaveBeenCalled();
});

it("opens a timeline delete confirmation and leaves the timeline unchanged on Cancel", async () => {
  const path = root + "/timeline?page=1";
  request.mockImplementation((url: string) => Promise.resolve(url === path
    ? { results: [{ ...timeline, id: 9 }], next: null } : { toggles: {} }));
  const { invalidate, wrapper } = fixture();
  render(<TimelineEditor />, { wrapper });
  fireEvent.click(await screen.findByRole("button", { name: "Delete Woodshop" }));
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAccessibleDescription('"Woodshop" is removed from your profile and public page.');
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.getByText("Woodshop")).toBeVisible();
  expect(request.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
  expect(invalidate).not.toHaveBeenCalled();
});
