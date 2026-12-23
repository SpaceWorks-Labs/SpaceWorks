import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { EvidenceUpload } from "./EvidenceUpload";
import { uploadToStorage } from "../../../lib/storageUpload";

vi.mock("../../../lib/storageUpload", () => ({ uploadToStorage: vi.fn() }));

// persona-fx-lending-r2 F2: a kept kiosk photo handed over in memory goes through the normal presigned upload, once.
it("uploads a handed-over in-memory photo through the presign path exactly once", async () => {
  vi.mocked(uploadToStorage).mockResolvedValue(new Response(null, { status: 204 }));
  const presign = vi.fn().mockResolvedValue({ evidence_id: 9, upload_url: "https://storage/staging", fields: { key: "k" }, object_key: "k" });
  const onUploaded = vi.fn();
  const photo = new File(["bytes"], "handover-1.png", { type: "image/png" });
  const { rerender } = render(<EvidenceUpload makerspaceId={1} evidenceType="return" presign={presign} onUploaded={onUploaded} initialFile={photo} />);
  await waitFor(() => expect(onUploaded).toHaveBeenLastCalledWith(9));
  expect(presign).toHaveBeenCalledWith(expect.objectContaining({ evidence_type: "return", content_type: "image/png", size_bytes: 5 }));
  const body = vi.mocked(uploadToStorage).mock.calls[0][1].body as FormData;
  expect(body.get("file")).toBe(photo);
  rerender(<EvidenceUpload makerspaceId={1} evidenceType="return" presign={presign} onUploaded={onUploaded} initialFile={photo} />);
  expect(presign).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Photo uploaded")).toBeTruthy();
});

// screens-02a F8: the browser fires no change event for the same file twice, so a failure offers its own retry.
it("sends the same photo again after a failed upload", async () => {
  vi.mocked(uploadToStorage).mockReset().mockRejectedValueOnce(new Error("Network lost")).mockResolvedValue(new Response(null, { status: 204 }));
  const presign = vi.fn().mockResolvedValue({ evidence_id: 11, upload_url: "https://storage/staging", fields: {}, object_key: "k" });
  const onUploaded = vi.fn();
  const { container } = render(<EvidenceUpload makerspaceId={1} evidenceType="return" presign={presign} onUploaded={onUploaded} />);
  const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
  fireEvent.change(input, { target: { files: [new File(["bytes"], "drill.png", { type: "image/png" })] } });
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  await waitFor(() => expect(onUploaded).toHaveBeenLastCalledWith(11));
  expect(uploadToStorage).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
});
