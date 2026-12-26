import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import type { Batch, BatchItem } from "./api";
import { PhotoBatchDialog } from "./PhotoBatchDialog";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));

const item = (over: Partial<BatchItem>): BatchItem => ({ id: 1, filename: "TNK-0001", status: "matched", match_kind: "number", holder_id: 11,
  holder_name: "Priya Raman", candidates: [], decision: "apply", state: "pending", error_code: "", thumbnail_url: "https://files.test/1.png", ...over });
const holders = [{ id: 11, name: "Priya Raman", number: "TNK-0001" }, { id: 12, name: "Sam Lee", number: "TNK-0002" }, { id: 13, name: "Sam Lee", number: "TNK-0003" }];
const batch = (over: Partial<Batch> = {}): Batch => ({ id: 5, kind: "member_card", event_id: null, state: "draft", remove_backgrounds: false,
  eraser_available: false, file_count: 4, applied_count: 0, skipped_count: 0, failed_count: 0, expires_at: "2026-11-18T00:00:00Z", holders,
  items: [item({}), item({ id: 2, filename: "Sam Lee", status: "ambiguous", holder_id: null, holder_name: "", decision: "skip", candidates: holders.slice(1) }),
    item({ id: 3, filename: "IMG_9", status: "unmatched", holder_id: null, holder_name: "", decision: "skip", match_kind: "" }),
    item({ id: 4, filename: "TNK-0002", status: "has_photo", holder_id: 12, holder_name: "Sam Lee", decision: "keep" })], ...over });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <PhotoBatchDialog open makerspaceId={3} kind="member_card" onClose={() => undefined} /></QueryClientProvider>);
const upload = (count = 1) => fireEvent.change(screen.getByLabelText("Photos or a zip of photos"),
  { target: { files: Array.from({ length: count }, (_, n) => new File(["x"], `p${n}.jpg`, { type: "image/jpeg" })) } });

describe("PhotoBatchDialog", () => {
  beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

  it("will not start until staff confirm the holders agreed", () => {
    show();
    expect(screen.getByRole("button", { name: "Choose photos or a zip" })).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    expect(screen.getByRole("button", { name: "Choose photos or a zip" })).toBeEnabled();
  });

  it("says what a half-finished upload means and how to start again (screens-08 S2)", async () => {
    let posts = 0;
    vi.mocked(staffRequest).mockImplementation(async (path) => {
      if (String(path).endsWith("/files") && ++posts > 1) throw new Error("offline");
      return batch();
    });
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload(25);
    expect(await screen.findByText(/Not every photo was uploaded, so nothing can be applied/)).toBeVisible();
    expect(screen.getByRole("button", { name: /Apply/ })).toBeDisabled();
  });

  it("says to unpack a zip that cannot fit one request, and sends nothing", () => {
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    const zip = new File(["x"], "photos.zip", { type: "application/zip" });
    Object.defineProperty(zip, "size", { value: 11 * 1024 * 1024 });
    fireEvent.change(screen.getByLabelText("Photos or a zip of photos"), { target: { files: [zip] } });
    expect(screen.getByRole("alert")).toHaveTextContent("Unpack the zip and choose the photos themselves");
    expect(staffRequest).not.toHaveBeenCalled();
  });

  it("sends only what is left when trying again", async () => {
    let posts = 0;
    vi.mocked(staffRequest).mockImplementation(async (path) => {
      if (String(path).endsWith("/files") && ++posts === 2) throw new Error("offline");
      return batch({ file_count: posts ? 20 : 0 });
    });
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload(25);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(posts).toBe(3));
    const sent = vi.mocked(staffRequest).mock.calls.filter(([path]) => String(path).endsWith("/files"))
      .map(([, init]) => (init?.body as FormData).getAll("files").length);
    expect(sent).toEqual([20, 5, 5]);
  });

  it("creates the batch with consent, uploads in chunks of 20 and shows the review table", async () => {
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 })).mockResolvedValue(batch());
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload(45);
    await screen.findByText("Matched");
    expect(staffRequest).toHaveBeenNthCalledWith(1, "/admin/makerspaces/3/card-photo-batches", { method: "POST",
      body: JSON.stringify({ kind: "member_card", event_id: null, holders_consented: true, remove_backgrounds: false }) });
    const posts = vi.mocked(staffRequest).mock.calls.filter(([path]) => String(path).endsWith("/files"));
    expect(posts).toHaveLength(3); // 20 + 20 + 5
    expect(screen.getByText("Pick one")).toBeVisible();
    expect(screen.getByText("No match")).toBeVisible();
    expect(screen.getByText("Has a photo")).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: "Remove backgrounds after upload" })).not.toBeInTheDocument();
  });

  it("lets staff pick for an ambiguous file, skip, and keep or replace an existing photo", async () => {
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 })).mockResolvedValue(batch());
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload();
    const pick = await screen.findByLabelText("Choose the person for Sam Lee");
    expect(Array.from((pick as HTMLSelectElement).options).map(option => option.text)).toEqual(["Skip this photo", "Sam Lee (TNK-0002)", "Sam Lee (TNK-0003)"]);
    fireEvent.change(pick, { target: { value: "13" } });
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/card-photo-batches/5/items/2",
      { method: "PATCH", body: JSON.stringify({ holder_id: 13 }) }));
    fireEvent.change(screen.getByLabelText("What to do with TNK-0002"), { target: { value: "replace" } });
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/card-photo-batches/5/items/4",
      { method: "PATCH", body: JSON.stringify({ decision: "replace" }) }));
  });

  it("applies the chosen photos, and offers the eraser follow-up only when it is available", async () => {
    const withEraser = batch({ eraser_available: true });
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 })).mockResolvedValue(withEraser);
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Remove backgrounds after upload" }));
    fireEvent.click(screen.getByRole("button", { name: "Apply 1 photo" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/card-photo-batches/5/apply",
      { method: "POST", body: JSON.stringify({ remove_backgrounds: true }) }));
  });

  it("labels the apply button for two photos ready to attach", async () => {
    const twoPhotos = batch({ file_count: 2, items: [
      item({}), item({ id: 2, filename: "TNK-0002", status: "has_photo", holder_id: 12, holder_name: "Sam Lee", decision: "replace" }),
    ] });
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 })).mockResolvedValue(twoPhotos);
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload(2);
    expect(await screen.findByRole("button", { name: "Apply 2 photos" })).toBeEnabled();
  });

  it("says a running batch goes on, and refreshes the list on close (screens-08 F6)", async () => {
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 })).mockResolvedValue(batch({ state: "applying", applied_count: 1 }));
    const onClose = vi.fn(), onDone = vi.fn();
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PhotoBatchDialog open makerspaceId={3} kind="member_card" onClose={onClose} onDone={onDone} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload();
    expect(await screen.findByText("You can close this. Photos keep being added in the background.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Close" }).at(-1)!);
    expect(onClose).toHaveBeenCalledOnce();
    expect(onDone).toHaveBeenCalledExactlyOnceWith(1);
    expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
  });

  it("shows progress while applying and the totals when done", async () => {
    vi.mocked(staffRequest).mockResolvedValueOnce(batch({ items: [], file_count: 0 }))
      .mockResolvedValue(batch({ state: "done", applied_count: 2, skipped_count: 2 }));
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
    upload();
    expect(await screen.findByText("Done: 2 photos attached, 2 skipped, 0 failed.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Apply/ })).not.toBeInTheDocument();
  });
});
