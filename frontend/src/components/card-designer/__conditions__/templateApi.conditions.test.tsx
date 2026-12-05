import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { designKey } from "../designerApi";
import { useApplyTemplate, useDeleteTemplate, useDuplicateTemplate, useImportTemplate, useRenameTemplate, useSaveAsTemplate } from "../templateApi";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), client, invalidate };
}

it("saves, imports, duplicates, renames and deletes space templates and refreshes their list", async () => {
  const { result, invalidate } = setup(() => ({
    save: useSaveAsTemplate(3), importFile: useImportTemplate(3), duplicate: useDuplicateTemplate(3),
    rename: useRenameTemplate(3), remove: useDeleteTemplate(3),
  }));
  const body = { design_id: 9, name: "Welcome", description: "" };
  const file = { version: 1 };
  request.mockResolvedValue({ id: 7 });
  await act(async () => {
    await result.current.save.mutateAsync(body);
    await result.current.importFile.mutateAsync(file);
    await result.current.duplicate.mutateAsync(7);
    await result.current.rename.mutateAsync({ pk: 7, name: "New" });
    await result.current.remove.mutateAsync(7);
  });
  expect(request.mock.calls).toEqual([
    ["/admin/makerspaces/3/card-templates", { method: "POST", body: JSON.stringify(body) }],
    ["/admin/makerspaces/3/card-templates/import", { method: "POST", body: JSON.stringify({ file }) }],
    ["/admin/card-templates/7/duplicate", { method: "POST", body: "{}" }],
    ["/admin/card-templates/7", { method: "PATCH", body: JSON.stringify({ name: "New" }) }],
    ["/admin/card-templates/7", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 5 }, () => [{ queryKey: ["card-templates", 3] }]));
});

it("applies the server response envelope as a design and keeps its unplaced fields", async () => {
  const { result, client } = setup(() => useApplyTemplate(9));
  const input = { template: 7, expected_revision: 4, keep_fields: true };
  const design = { id: 9, revision: 5, document: { front: { layers: [] } } };
  request.mockResolvedValue({ design, unplaced_fields: ["holder_number"] });
  let applied: unknown;
  await act(async () => { applied = await result.current.mutateAsync(input); });
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/card-designs/9/apply-template", { method: "POST", body: JSON.stringify(input) });
  expect(applied).toEqual({ ...design, unplaced_fields: ["holder_number"] });
  expect(client.getQueryData(designKey(9))).toEqual(design);
});

it.each([
  [409, "card_design_conflict", { revision: ["Someone else saved this design. Reload to see their changes."] }, "Someone else saved this design. Reload to see their changes."],
  [400, "invalid", { template: ["This template is for a different kind of design."] }, "This template is for a different kind of design."],
  [403, "permission_denied", { detail: "You cannot edit this card design." }, "You cannot edit this card design."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  [503, "service_unavailable", { detail: "Templates are unavailable." }, "Templates are unavailable."],
] as const)("preserves a %s %s apply response and keeps the draft on failure", async (status, code, body, message) => {
  const { result, client } = setup(() => useApplyTemplate(9));
  const draft = { id: 9, revision: 4 };
  client.setQueryData(designKey(9), draft);
  request.mockRejectedValue(new StructuredApiError(status, { ...body, code }));
  await act(async () => {
    await expect(result.current.mutateAsync({ template: 7, expected_revision: 4, keep_fields: true }))
      .rejects.toMatchObject({ status, code, message });
  });
  expect(client.getQueryData(designKey(9))).toEqual(draft);
});

it("reloads the design after a stale template revision and preserves the submitted selection", async () => {
  const { result, client, invalidate } = setup(() => useApplyTemplate(9));
  const draft = { id: 9, revision: 4 };
  const input = { template: 7, expected_revision: 4, keep_fields: true };
  client.setQueryData(designKey(9), draft);
  const message = "Someone else saved this design. Reload to see their changes.";
  request.mockRejectedValue(new StructuredApiError(409, { code: "card_design_conflict", revision: [message] }));
  await act(async () => {
    await expect(result.current.mutateAsync(input)).rejects.toMatchObject({ status: 409, code: "card_design_conflict", message });
  });
  expect(client.getMutationCache().getAll()[0].state.variables).toEqual(input);
  expect(client.getQueryData(designKey(9))).toEqual(draft);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: designKey(9) });
});
