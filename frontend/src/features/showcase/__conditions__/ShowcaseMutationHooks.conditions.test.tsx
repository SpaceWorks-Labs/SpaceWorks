import { ownProfileKey } from "../../profile/edit/profileEditApi";
import { createProject, myProjectsKey, useHideMutations, useProjectMutation } from "../api";
import { acceptInvite, declineInvite, liftBlock, markNoticesSeen, projectNoticeCountKey, projectNoticesKey, useNoticeMutation } from "../noticesApi";
import type { ProjectDraft } from "../types";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { PropsWithChildren } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, invalidate, wrapper };
}


it("normalizes a project draft and refreshes both project and profile queries", async () => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useProjectMutation(createProject), { wrapper });
  const draft: ProjectDraft = { title: "  Arm  ", subtitle: "  Lab  ", description: "", tags: [], links: [{ label: "  Docs ", url: " https://example.test " }, { label: "", url: "" }],
    public_visible: false, status: "in_progress", started_on: "", finished_on: "" };
  memberRequest.mockResolvedValue({ id: 7 });
  await result.current.mutateAsync(draft);
  expect(memberRequest).toHaveBeenCalledExactlyOnceWith("/member/projects", {
    method: "POST", body: JSON.stringify({ title: "Arm", subtitle: "Lab", description: "", tags: [],
      links: [{ label: "Docs", url: "https://example.test" }], public_visible: false, status: "in_progress", started_on: null, finished_on: null }),
  });
  expect(invalidate.mock.calls).toEqual([[{ queryKey: myProjectsKey }], [{ queryKey: ownProfileKey }], [{ queryKey: ["member", "showcase"] }]]);
});

it("hides a project with its reason and restores it through staff, refreshing only that space", async () => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useHideMutations(5), { wrapper });
  staffRequest.mockResolvedValue({});
  await result.current.hide.mutateAsync({ kind: "project", project_id: 7, reason: "Duplicate" });
  await result.current.restore.mutateAsync(9);
  expect(staffRequest.mock.calls).toEqual([
    ["/admin/makerspaces/5/showcase/hides", { method: "POST", body: '{"kind":"project","project_id":7,"reason":"Duplicate"}' }],
    ["/admin/makerspaces/5/showcase/hides/9", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ["staff", "showcase", 5] }], [{ queryKey: ["staff", "showcase", 5] }]]);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [503, "unavailable", "Showcase settings are unavailable.", "Showcase settings are unavailable."],
] as const)("preserves the rejected moderation action %s %s without invalidation", async (status, code, detail, message) => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useHideMutations(5), { wrapper });
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  await expect(result.current.restore.mutateAsync(9)).rejects.toMatchObject({ status, code, message });
  expect(invalidate).not.toHaveBeenCalled();
});

it("routes project notice actions and invalidates the owner notices, nav badge and projects", async () => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => ({
    seen: useNoticeMutation(6, markNoticesSeen), accept: useNoticeMutation(6, acceptInvite),
    decline: useNoticeMutation(6, declineInvite), lift: useNoticeMutation(6, liftBlock),
  }), { wrapper });
  memberRequest.mockResolvedValue(undefined);
  await result.current.seen.mutateAsync(undefined);
  await result.current.accept.mutateAsync(8);
  await result.current.decline.mutateAsync(9);
  await result.current.lift.mutateAsync(11);
  expect(memberRequest.mock.calls).toEqual([
    ["/member/project-notices", { method: "POST" }],
    ["/member/project-notices/invites/8", { method: "POST" }],
    ["/member/project-notices/invites/9", { method: "DELETE" }],
    ["/member/project-notices/blocks/11", { method: "DELETE" }],
  ]);
  for (const queryKey of [projectNoticesKey(6), projectNoticeCountKey, myProjectsKey]) {
    expect(invalidate.mock.calls.filter(([input]) => JSON.stringify(input?.queryKey) === JSON.stringify(queryKey))).toHaveLength(4);
  }
});

it("returns a concealed notice refusal without invalidating the recipient or badge", async () => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => useNoticeMutation(6, acceptInvite), { wrapper });
  memberRequest.mockRejectedValue(apiError(404, { code: "not_found", detail: "Not found." }));
  await expect(result.current.mutateAsync(8)).rejects
    .toMatchObject({ status: 404, code: "not_found", message: "This item doesn't exist or you can't access it." });
  expect(invalidate).not.toHaveBeenCalled();
});
