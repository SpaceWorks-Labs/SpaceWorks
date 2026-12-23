import { render, screen, waitFor } from "@testing-library/react";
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
