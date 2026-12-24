import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../lib/api";
import { SheetPreviewDialog } from "./SheetPreviewDialog";
import { StaffPhotoDialog } from "./StaffPhotoDialog";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));
vi.mock("../../components/photo-crop/PhotoPicker", () => ({
  PhotoPicker: ({ onPhoto, disabled, busy }: { onPhoto: (blob: Blob) => void; disabled: boolean; busy: boolean }) =>
    <button type="button" disabled={disabled || busy} onClick={() => onPhoto(new Blob(["photo"], { type: "image/jpeg" }))}>Choose a photo</button>,
}));
vi.mock("../cardEraser/CutoutPanel", () => ({ CutoutPanel: ({ photoSet }: { photoSet?: boolean }) => photoSet === false ? null : <p>Eraser</p> }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}

it("locks the sheet-preview dialog while starting a print job and shows translated back-sheet alt text", async () => {
  let rejectJob!: (error: unknown) => void;
  request.mockResolvedValueOnce({ total: 1, per_page: 8, sheets: 1, paper: "a4", order: "duplex", front: null, back: "/back.png" })
    .mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectJob = reject; }));
  const close = vi.fn();
  const { client } = mount(<SheetPreviewDialog open onClose={close} filter={{}} previewPath="/sheet-preview" jobsPath="/jobs" />);
  expect(await screen.findByAltText("The same sheet's backs, mirrored so each back lands behind its front when printed on both sides along the long edge.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Start print job" }));
  expect(await screen.findByRole("button", { name: "Starting…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Close dialog" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  rejectJob(new StructuredApiError(403, { code: "permission_denied", detail: "You cannot start a print job." }));
  expect(await screen.findByText("You cannot start a print job.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
});

it("locks the staff photo dialog until its upload finishes", async () => {
  let rejectUpload!: (error: unknown) => void;
  request.mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectUpload = reject; }));
  const close = vi.fn();
  mount(<StaffPhotoDialog holderName="Priya" photoPath="/photo" onClose={close} onSaved={vi.fn()} />);
  const dialog = screen.getByRole("dialog", { name: "Card photo for Priya" });
  fireEvent.click(within(dialog).getByRole("checkbox", { name: "Priya agreed to this photo being stored privately and printed on their card." }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Choose a photo" }));
  expect(within(dialog).getByRole("button", { name: "Close" })).toBeDisabled();
  expect(within(dialog).getByRole("button", { name: "Close dialog" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  await waitFor(() => expect(rejectUpload).toBeTypeOf("function"));
  rejectUpload(new StructuredApiError(503, { code: "service_unavailable", detail: "The private upload is unavailable." }));
  expect(await within(dialog).findByText("The private upload is unavailable.")).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Close" })).toBeEnabled();
});

it("offers the background eraser only for a card that has a photo (screens-08 F17)", () => {
  const first = mount(<StaffPhotoDialog holderName="Priya" photoPath="/photo" photoSet={false} onClose={vi.fn()} onSaved={vi.fn()} />);
  expect(screen.queryByText("Eraser")).toBeNull();
  first.unmount();
  const withPhoto = mount(<StaffPhotoDialog holderName="Priya" photoPath="/photo" photoSet onClose={vi.fn()} onSaved={vi.fn()} />);
  expect(screen.getByText("Eraser")).toBeVisible();
  withPhoto.unmount();
  mount(<StaffPhotoDialog holderName="Priya" photoPath="/photo" photoSet cutout={false} onClose={vi.fn()} onSaved={vi.fn()} />);
  expect(screen.queryByText("Eraser")).toBeNull();
  expect(request).not.toHaveBeenCalledWith(expect.stringContaining("cutout"));
});
