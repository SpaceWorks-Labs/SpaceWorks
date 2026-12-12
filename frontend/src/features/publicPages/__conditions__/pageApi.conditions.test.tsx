import { editorKey, usePageOperation, type PageOperation } from "../pageApi";
import { editorFixture } from "../pageFixtures";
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


const owner = { kind: "makerspace", id: 7 } as const;
const path = "/admin/makerspaces/7/public-page/";
const draft = editorFixture();
const editor = { ...draft, version: 3 };

it.each([
  [{ action: "save", version: 2, document: draft.document }, "", "PUT", { version: 2, document: draft.document }],
  [{ action: "publish", version: 2, draft_revision_id: "rev-2" }, "publish/", "POST", { version: 2, draft_revision_id: "rev-2" }],
  [{ action: "unpublish", version: 2 }, "unpublish/", "POST", { version: 2 }],
  [{ action: "handle", version: 2, handle: "new" }, "handle/", "PUT", { version: 2, handle: "new" }],
  [{ action: "release_handle", version: 2 }, "handle/", "DELETE", { version: 2 }],
  [{ action: "delete_asset", version: 2, id: 9 }, "assets/9/", "DELETE", { version: 2 }],
] satisfies [PageOperation, string, string, object][])("sends the versioned page operation %j and refreshes its dependent queries", async (input, suffix, method, body) => {
  const { client, wrapper, invalidate } = setup();
  const { result } = renderHook(() => usePageOperation(owner), { wrapper });
  staffRequest.mockResolvedValue(editor);
  await result.current.mutateAsync(input);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path + suffix, { method, body: JSON.stringify(body) });
  expect(client.getQueryData(editorKey(owner))).toEqual(editor);
  for (const key of ["public-page", "page-handle", "public-organization", "public-page-collection", "organizations", "public-event", "public-event-website", "page-revisions"]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey: [key] });
  }
});

it("previews without changing the editor cache and uploads an asset with its alt text and version", async () => {
  const { client, wrapper, invalidate } = setup();
  const { result } = renderHook(() => usePageOperation(owner), { wrapper });
  const preview = { title: "Preview", sections: [] };
  client.setQueryData(editorKey(owner), draft);
  const file = new File(["sample"], "sample.png", { type: "image/png" });
  staffRequest.mockImplementation(async url => url.endsWith("/preview/") ? preview : { state: editor });
  await expect(result.current.mutateAsync({ action: "preview", document: draft.document, version: 2 })).resolves.toEqual(preview);
  expect(client.getQueryData(editorKey(owner))).toEqual(draft);
  expect(invalidate).not.toHaveBeenCalled();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path + "preview/", {
    method: "POST", body: JSON.stringify({ document: draft.document, version: 2 }),
  });
  await expect(result.current.mutateAsync({ action: "upload", version: 2, file, alt_text: "Sample photo" })).resolves.toEqual(editor);
  const [url, config] = staffRequest.mock.calls[1];
  expect(url).toBe(path + "assets/");
  expect(config.method).toBe("POST");
  expect([...config.body.entries()]).toEqual([["version", "2"], ["file", file], ["alt_text", "Sample photo"]]);
  expect(client.getQueryData(editorKey(owner))).toEqual(editor);
});

it.each([
  [409, "stale_version", "The page changed. Reload before trying again.", "Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [503, "unavailable", "Publishing is temporarily unavailable.", "Publishing is temporarily unavailable."],
] as const)("keeps the rejected page operation %s %s out of the cache", async (status, code, detail, message) => {
  const { client, wrapper, invalidate } = setup();
  client.setQueryData(editorKey(owner), draft);
  const { result } = renderHook(() => usePageOperation(owner), { wrapper });
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  await expect(result.current.mutateAsync({ action: "publish", version: 2, draft_revision_id: "rev-2" }))
    .rejects.toMatchObject({ status, code, message });
  expect(client.getQueryData(editorKey(owner))).toEqual(draft);
  expect(invalidate).not.toHaveBeenCalled();
});
