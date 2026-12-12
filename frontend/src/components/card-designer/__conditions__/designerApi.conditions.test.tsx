import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { designKey, useApproveDesign, usePublishDesign, useRejectDesign, useResetDesign, useSubmitDesign } from "../designerApi";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), client, invalidate };
}

it.each([
  ["publish", usePublishDesign, {}],
  ["submit", useSubmitDesign, {}],
  ["approve", useApproveDesign, {}],
  ["reject", useRejectDesign, { note: "Update the holder name" }],
  ["reset", useResetDesign, { template: "classic", theme: "dark" }],
] as const)("posts the %s design action and caches the returned revision", async (action, useAction, body) => {
  const saved = { id: 9, revision: 8 };
  request.mockResolvedValue(saved);
  const { result, client } = setup(() => useAction(9));
  await act(async () => { await result.current.mutateAsync(body); });
  expect(request).toHaveBeenCalledExactlyOnceWith(`/admin/card-designs/9/${action}`, { method: "POST", body: JSON.stringify(body) });
  expect(client.getQueryData(designKey(9))).toEqual(saved);
});

it.each([
  [403, "permission_denied", "You cannot edit this card design.", "You cannot edit this card design."],
  [403, "permission_denied", "This design needs approval. Submit it for approval instead.", "This design needs approval. Submit it for approval instead."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [503, "service_unavailable", "Design service unavailable.", "Design service unavailable."],
] as const)("passes through a %s %s design action response and leaves the draft cached", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { result, client } = setup(() => usePublishDesign(9));
  const draft = { id: 9, revision: 7 };
  client.setQueryData(designKey(9), draft);
  await act(async () => {
    await expect(result.current.mutateAsync({})).rejects.toMatchObject({ status, code, message });
  });
  expect(client.getQueryData(designKey(9))).toEqual(draft);
  expect(request).toHaveBeenCalledTimes(1);
});
