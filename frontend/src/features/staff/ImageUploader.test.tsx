import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest, publicV1Request, staffRequest } from "../../lib/api";
import { ImageUploader, uploadPublicImage } from "./ImageUploader";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://bucket.test"); });
vi.mock("../../lib/api", () => ({ memberRequest: vi.fn(), publicV1Request: vi.fn(), staffRequest: vi.fn() }));
describe("ImageUploader member sessions", () => {
  beforeEach(() => { vi.clearAllMocks(); });
  it("uses the supplied member session for both presign and attach", async () => {
    vi.mocked(publicV1Request).mockResolvedValue({ public_image_max_bytes: 10000 });
    vi.mocked(memberRequest).mockResolvedValueOnce({ object_key: "profiles/3/image", url: "https://bucket.test", method: "PUT" }).mockResolvedValueOnce({});
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 200 }));
    try {
      await uploadPublicImage("/member/makerspaces/3/profile/image", new File(["image"], "face.png", { type: "image/png" }), { project_id: 2, size: 999 }, memberRequest);
      expect(memberRequest).toHaveBeenNthCalledWith(1, "/member/makerspaces/3/profile/image", expect.objectContaining({ method: "POST" }));
      expect(memberRequest).toHaveBeenNthCalledWith(2, "/member/makerspaces/3/profile/image", { method: "PUT", body: JSON.stringify({ object_key: "profiles/3/image", project_id: 2, size: 999 }) });
      expect(JSON.parse(String(vi.mocked(memberRequest).mock.calls[0][1]?.body))).toEqual({
        content_type: "image/png", filename: "face.png", project_id: 2, size: 5,
      });
      expect(staffRequest).not.toHaveBeenCalled();
    } finally { fetchMock.mockRestore(); }
  });
  it("uploads a large photo shrunk, and tells the presign the smaller size", async () => {
    vi.stubGlobal("createImageBitmap", vi.fn(async () => ({ width: 4000, height: 3000, close: vi.fn() })));
    const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: vi.fn() } as never);
    const toBlob = vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done, type) => done(new Blob(["ab"], { type })));
    vi.mocked(publicV1Request).mockResolvedValue({ public_image_max_bytes: 10000 });
    vi.mocked(staffRequest).mockResolvedValueOnce({ object_key: "items/1/image", url: "https://bucket.test", method: "PUT" }).mockResolvedValueOnce({});
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 200 }));
    try {
      await uploadPublicImage("/admin/items/1/image", new File(["a large original"], "item.png", { type: "image/png" }));
      expect(JSON.parse(String(vi.mocked(staffRequest).mock.calls[0][1]?.body))).toMatchObject({ content_type: "image/png", size: 2 });
      expect((fetchMock.mock.calls[0][1]?.body as File).size).toBe(2);
    } finally {
      fetchMock.mockRestore(); toBlob.mockRestore(); context.mockRestore(); vi.unstubAllGlobals();
    }
  });
  it("clears a project image using the member session", async () => {
    vi.mocked(memberRequest).mockResolvedValue({}); const changed = vi.fn();
    render(<ImageUploader endpoint="/member/makerspaces/3/profile/image" currentUrl="https://image.test" label="Avatar" clearQuery="?project_id=2" request={memberRequest} onChanged={changed} />);
    fireEvent.click(screen.getByText("Remove"));
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/profile/image?project_id=2", { method: "DELETE" });
    expect(staffRequest).not.toHaveBeenCalled();
  });
});
