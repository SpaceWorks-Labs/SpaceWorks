import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { PhotoBatchDialog } from "../PhotoBatchDialog";
import type { Batch } from "../api";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/card-photo-batches";
const draft: Batch = { id: 5, kind: "member_card", event_id: null, state: "draft", remove_backgrounds: false,
  eraser_available: false, file_count: 1, applied_count: 0, skipped_count: 0, failed_count: 0, expires_at: "",
  holders: [{ id: 7, name: "Asha", number: "LAB-7" }], items: [{ id: 9, filename: "LAB-7.jpg", status: "matched",
    match_kind: "number", holder_id: 7, holder_name: "Asha", candidates: [], decision: "apply", state: "pending", error_code: "", thumbnail_url: "" }] };
const key = ["card-photo-batch", 3, 5];

function open() {
  const done = vi.fn();
  const close = vi.fn();
  return { ...mount(<PhotoBatchDialog open makerspaceId={3} kind="member_card" onClose={close} onDone={done} />), done, close };
}

function upload() {
  fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
  const file = new File(["jpg"], "LAB-7.jpg", { type: "image/jpeg" });
  fireEvent.change(screen.getByLabelText("Photos or a zip of photos"), { target: { files: [file] } });
  return file;
}

it("cannot start a batch directly from its file input before consent", () => {
  const { client } = open();
  const input = screen.getByLabelText("Photos or a zip of photos");
  expect(input).toBeDisabled();
  fireEvent.change(input, { target: { files: [new File(["jpg"], "LAB-7.jpg", { type: "image/jpeg" })] } });
  expect(client.getMutationCache().getAll()).toEqual([]);
  expect(request).not.toHaveBeenCalled();
});

it("uploads a multipart file, applies once while pending and updates the batch cache", async () => {
  let finish!: (value: Batch) => void;
  const completed = { ...draft, state: "done" as const, applied_count: 1 };
  request.mockImplementation(async (_path, init) => init?.method === "POST" && _path.endsWith("/apply")
    ? new Promise(resolve => { finish = resolve; }) : draft);
  const { client, done } = open();
  const file = upload();
  const apply = await screen.findByRole("button", { name: "Apply 1 photo" });
  await waitFor(() => {
    const call = request.mock.calls.find(([url]) => url === `${path}/5/files`);
    expect(call?.[1]?.method).toBe("POST");
    expect((call?.[1]?.body as FormData).getAll("files")).toEqual([file]);
  });
  fireEvent.click(apply);
  await waitFor(() => expect(apply).toBeDisabled());
  fireEvent.click(apply);
  expect(request.mock.calls.filter(([url]) => url.endsWith("/apply"))).toEqual([
    [`${path}/5/apply`, { method: "POST", body: "{}" }],
  ]);
  finish(completed);
  expect(await screen.findByText("Done: 1 photos attached, 0 skipped, 0 failed.")).toBeVisible();
  expect(client.getQueryData(key)).toEqual(completed);
  await waitFor(() => expect(done).toHaveBeenCalledExactlyOnceWith(1));
});

it("labels the apply button for two photos selected in review", async () => {
  const [matched] = draft.items;
  request.mockResolvedValue({ ...draft, file_count: 2, items: [matched, { ...matched, id: 10, filename: "LAB-8.jpg" }] });
  open();
  upload();
  expect(await screen.findByRole("button", { name: "Apply 2 photos" })).toBeEnabled();
});

it("cancels an uploaded draft without applying any photos", async () => {
  request.mockResolvedValue(draft);
  const { close } = open();
  upload();
  await screen.findByRole("button", { name: "Apply 1 photo" });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith(`${path}/5`, { method: "DELETE" }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([[`${path}/5`, { method: "DELETE" }]]);
  expect(request.mock.calls.some(([url]) => url.endsWith("/apply"))).toBe(false);
  expect(close).toHaveBeenCalledTimes(1);
});

it.each([
  [400, "invalid", "Finish or cancel an open photo batch first.", "Finish or cancel an open photo batch first."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("explains %s %s without uploading or applying anything", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { client } = open();
  upload();
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: /apply|retry/i })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: JSON.stringify({
    kind: "member_card", event_id: null, holders_consented: true, remove_backgrounds: false,
  }) });
});

it("keeps a batch open during the first upload and deletes its draft after the upload fails", async () => {
  const { within } = await import("@testing-library/react");
  let failUpload!: (error: Error) => void;
  const failure = new StructuredApiError(503, { code: "service_unavailable", detail: "The photo upload service is unavailable." });
  request.mockImplementation(async (url, init) => {
    if (url.endsWith("/files")) return new Promise((_resolve, reject) => { failUpload = reject; });
    if (init?.method === "DELETE" || url === path) return draft;
    throw failure; // No readable batch data is available to the dialog.
  });
  const { close, client } = open();
  upload();
  await waitFor(() => expect(failUpload).toBeTypeOf("function"));
  const dialog = screen.getByRole("dialog", { name: "Upload many photos" });
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeDisabled();
  expect(within(dialog).getByRole("button", { name: "Close dialog" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  expect(request.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);

  failUpload(new StructuredApiError(413, { code: "upload_too_large", detail: "The photo archive is too large." }));
  expect(await screen.findByText("The photo archive is too large.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 413, code: "upload_too_large" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([[path + "/5", { method: "DELETE" }]]);
});


it("renders matched photos in a responsive list with named actions", async () => {
  const { within } = await import("@testing-library/react");
  request.mockResolvedValue(draft);
  open();
  upload();
  const list = await screen.findByRole("list", { name: "Photos and the people they match" });
  expect(screen.getByText("1 photo uploaded.", { exact: true })).toBeVisible();
  const photo = within(list).getByRole("listitem");
  expect(within(photo).getByText("LAB-7.jpg", { exact: true })).toBeVisible();
  expect(within(photo).getByRole("combobox", { name: "What to do with LAB-7.jpg" })).toBeEnabled();
});
