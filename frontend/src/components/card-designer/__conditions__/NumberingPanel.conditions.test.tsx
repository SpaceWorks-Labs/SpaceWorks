import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { NumberingPanel } from "../NumberingPanel";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/card-number-schemes";
const key = ["card-number-schemes", 3];
const scheme = { title_id: null, prefix: "LAB", pattern: "{PREFIX}-{SEQ:4}", draft_prefix: "LAB", draft_pattern: "{PREFIX}-{SEQ:4}",
  pending: false, published_at: "2026-11-01T00:00:00Z", preview: [] };
const schemes = { default: scheme, titles: [{ ...scheme, title_id: 8 }] };
const show = (titleId: number | null = null, canEdit = true) => mount(<NumberingPanel makerspaceId={3} titleId={titleId} canEdit={canEdit} />);

it.each([[null, path], [8, `${path}/titles/8`]] as const)("saves a draft for title %s and reloads both draft and live numbering", async (titleId, writePath) => {
  const saved = { ...scheme, title_id: titleId, draft_prefix: "NEW", pending: true };
  let finish!: (value: typeof saved) => void;
  request.mockResolvedValueOnce(schemes).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(titleId === null ? { ...schemes, default: saved } : { ...schemes, titles: [saved] });
  const { invalidate } = show(titleId);
  const prefix = await screen.findByRole("textbox", { name: "Prefix" });
  expect(prefix).toHaveValue("LAB");
  expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
  fireEvent.change(prefix, { target: { value: "new" } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls.filter(([, init]) => init?.method === "PUT")).toEqual([
    [writePath, { method: "PUT", body: JSON.stringify({ prefix: "NEW", pattern: "{PREFIX}-{SEQ:4}" }) }],
  ]);
  finish(saved);
  expect(await screen.findByText("Draft: goes live when this design is published")).toBeVisible();
  expect(screen.getByText("Live now: LAB-{SEQ:4}")).toBeVisible(); // the live prefix fills {PREFIX}
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
});

it("keeps numbering read-only for an actor without edit authority", async () => {
  request.mockResolvedValue(schemes);
  show(null, false);
  expect(await screen.findByRole("textbox", { name: "Prefix" })).toHaveAttribute("readonly");
  expect(screen.queryByRole("button", { name: "Save draft" })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("places local prefix validation on the prefix input and sends nothing", async () => {
  request.mockResolvedValue(schemes);
  show();
  const prefix = await screen.findByRole("textbox", { name: "Prefix" });
  fireEvent.change(prefix, { target: { value: "A" } });
  expect(prefix).toHaveAccessibleDescription(/Use 2 to 6 capital letters or digits\./);
  expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
] as const)("explains %s %s and keeps the numbering draft", async (status, code, detail, message) => {
  request.mockResolvedValueOnce(schemes).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const { client, invalidate } = show();
  const prefix = await screen.findByRole("textbox", { name: "Prefix" });
  fireEvent.change(prefix, { target: { value: "NEW" } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(prefix).toHaveValue("NEW");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries a 503 numbering read and restores the editor", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Numbering unavailable." }))
    .mockResolvedValueOnce(schemes);
  const { client } = show();
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("textbox", { name: "Prefix" })).toHaveValue("LAB");
  expect(request.mock.calls).toEqual([[path], [path]]);
});
