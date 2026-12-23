import { expect, it, vi } from "vitest";
import { publicV1Request, staffRequest } from "../../lib/api";
import { uploadPublicImage } from "./ImageUploader";

vi.mock("../../lib/api", () => ({ memberRequest: vi.fn(), publicV1Request: vi.fn(), staffRequest: vi.fn() }));

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts).
vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://bucket.test");

it("P7-F1: a failed upload-limit read is retried on the next upload instead of failing every upload until reload", async () => {
  vi.mocked(publicV1Request).mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ public_image_max_bytes: 10000 });
  vi.mocked(staffRequest).mockResolvedValueOnce({ object_key: "items/1/image", url: "https://bucket.test", method: "PUT" }).mockResolvedValueOnce({});
  const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 200 }));
  try {
    const file = new File(["image"], "item.png", { type: "image/png" });
    await expect(uploadPublicImage("/admin/items/1/image", file)).rejects.toThrow("offline");
    await uploadPublicImage("/admin/items/1/image", file);
    expect(publicV1Request).toHaveBeenCalledTimes(2);
    expect(staffRequest).toHaveBeenNthCalledWith(1, "/admin/items/1/image", expect.objectContaining({ method: "POST" }));
  } finally { fetchMock.mockRestore(); }
});
