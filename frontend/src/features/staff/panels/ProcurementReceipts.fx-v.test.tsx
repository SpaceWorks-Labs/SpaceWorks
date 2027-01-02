import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { ProcurementReceipts } from "./ProcurementReceipts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));
beforeEach(() => { staffRequest.mockReset(); });
afterEach(() => vi.unstubAllGlobals());

it("refreshes successful receipts when a later attachment fails and identifies the files", async () => {
  const onChanged = vi.fn();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
  staffRequest.mockImplementation(async (path: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body));
    if (path.endsWith("/presign")) return { object_key: body.filename, upload: { method: "PUT", url: "/upload" } };
    if (body.object_key === "second.pdf") throw new StructuredApiError(409, { code: "receipt_invalid", detail: "Receipt could not be verified." });
    return {};
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <ProcurementReceipts itemId={3} receipts={[]} onChanged={onChanged} />
  </QueryClientProvider>);
  const input = screen.getByLabelText("Add receipt");
  fireEvent.change(input, { target: { files: ["first.pdf", "second.pdf", "third.pdf"].map(name => new File(["pdf"], name, { type: "application/pdf" })) } });
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not upload second.pdf. Receipt could not be verified. Already attached: first.pdf.");
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(staffRequest).toHaveBeenCalledTimes(4);
  expect(input).toHaveValue("");
});

it("uses the canonical MIME when a browser reports a JPEG alias", async () => {
  const storage = vi.fn().mockResolvedValue({ ok: true });
  vi.stubGlobal("fetch", storage);
  staffRequest.mockResolvedValueOnce({ object_key: "receipt-key", upload: { method: "POST", url: "/upload", fields: { key: "receipt-key" } } })
    .mockResolvedValueOnce({});
  const onChanged = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <ProcurementReceipts itemId={3} receipts={[]} onChanged={onChanged} />
  </QueryClientProvider>);
  const input = screen.getByLabelText("Add receipt");
  expect(input.getAttribute("accept")?.split(",")).toEqual(expect.arrayContaining([".jfif", ".jpe"]));
  fireEvent.change(input, { target: { files: [new File(["jpg"], "receipt.jfif", { type: "image/pjpeg" })] } });
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(JSON.parse(String(staffRequest.mock.calls[0][1].body))).toEqual({ filename: "receipt.jfif", size: 3, content_type: "image/jpeg" });
  expect((storage.mock.calls[0][1].body as FormData).get("file")).toMatchObject({ name: "receipt.jfif", type: "image/jpeg" });
});

it("retains the receipt link and hides delete controls when the purchase is settled", () => {
  render(<QueryClientProvider client={new QueryClient()}>
    <ProcurementReceipts itemId={3} receipts={[{ id: 6, created_at: "2026-12-01T10:00:00Z", uploaded_by: 1, uploaded_by_username: "buyer" }]}
      onChanged={vi.fn()} canDelete={false} />
  </QueryClientProvider>);
  expect(screen.getByRole("button", { name: "View" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Receipt actions" })).toBeNull();
});
