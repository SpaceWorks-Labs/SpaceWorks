import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import type { Batch } from "./api";
import { PhotoBatchDialog } from "./PhotoBatchDialog";
import { SheetPreviewDialog } from "../cards/SheetPreviewDialog";
import { PhotoBatchReview } from "./PhotoBatchReview";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

const batch: Batch = { id: 5, kind: "member_card", event_id: null, state: "done", remove_backgrounds: false,
  eraser_available: false, file_count: 1, applied_count: 1, skipped_count: 0, failed_count: 0, expires_at: "2027-01-01T00:00:00Z", holders: [], items: [] };

it("reports a completed batch only once as callback props change", async () => {
  const done = vi.fn();
  vi.mocked(staffRequest).mockResolvedValueOnce({ ...batch, state: "draft" }).mockResolvedValue(batch);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = () => <QueryClientProvider client={client}>
    <PhotoBatchDialog open makerspaceId={3} kind="member_card" onClose={() => undefined} onDone={count => done(count)} />
  </QueryClientProvider>;
  const { rerender } = render(view());
  fireEvent.click(screen.getByRole("checkbox", { name: /agreed to them being stored privately/ }));
  fireEvent.change(screen.getByLabelText("Photos or a zip of photos"), {
    target: { files: [new File(["x"], "holder.jpg", { type: "image/jpeg" })] },
  });
  await waitFor(() => expect(done).toHaveBeenCalledExactlyOnceWith(1));
  rerender(view());
  rerender(view());
  expect(done).toHaveBeenCalledExactlyOnceWith(1);
});

it("explains an attachment failure without attributing it to background removal", () => {
  render(<PhotoBatchReview batch={{ ...batch, items: [{ id: 1, filename: "holder.jpg", status: "matched", match_kind: "number",
    holder_id: 1, holder_name: "Jo", candidates: [], decision: "apply", state: "failed", error_code: "apply_failed", thumbnail_url: "" }] }}
    disabled onChoose={() => undefined} />);
  expect(screen.getByText("This photo could not be attached.")).toBeVisible();
});

it("hides a previous selected card sheet while a new selection is loading", async () => {
  vi.mocked(staffRequest).mockReset().mockResolvedValueOnce({ total: 1, per_page: 8, sheets: 1, paper: "a4", order: "duplex",
    front: "data:image/png;base64,AAA", back: null, mixed_sizes: false }).mockImplementation(() => new Promise(() => undefined));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = (card: number) => <QueryClientProvider client={client}><SheetPreviewDialog open
    onClose={() => undefined} previewPath="/admin/card-preview" jobsPath="/admin/card-jobs" filter={{ card_ids: [card] }} /></QueryClientProvider>;
  const { rerender } = render(view(1));
  expect(await screen.findByRole("img", { name: /card fronts/ })).toHaveAttribute("src", "data:image/png;base64,AAA");
  rerender(view(2));
  expect(screen.queryByRole("img", { name: /card fronts/ })).toBeNull();
});
