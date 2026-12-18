import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StageAnswerFiles } from "./StageAnswerFiles";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api/client", async original => ({ ...await original<object>(), staffFetch: request }));
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("immutable answer file projection", () => {
  it("does not turn bare asset IDs, foreign-event paths or external URLs into read controls", () => {
    render(<StageAnswerFiles eventId={41} value={[
      { asset_id: 91, generation: 1, sha256: "a".repeat(64) },
      { download_url: "https://untrusted.test/file" },
      { download_url: "/admin/events/42/stage-files/91/download/?revision=1" },
    ]} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("downloads from the disclosed revision and keeps the canonical extension", async () => {
    render(<StageAnswerFiles eventId={41} value={[{ download_url: "/api/v1/admin/events/41/stage-files/91/download/?response_revision=1" }]} />);
    request.mockResolvedValue(new Response("pdf", { headers: { "Content-Type": "application/pdf",
      "Content-Disposition": 'attachment; filename="stage-file"' } }));
    const NativeURL = URL;
    vi.stubGlobal("URL", class extends NativeURL {
      static createObjectURL = vi.fn(() => "blob:stage");
      static revokeObjectURL = vi.fn();
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    fireEvent.click(screen.getByRole("button", { name: "Download disclosed file 1" }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    expect(request).toHaveBeenCalledWith("/admin/events/41/stage-files/91/download/?response_revision=1",
      expect.objectContaining({ cache: "no-store" }));
    expect(click.mock.contexts[0]).toHaveProperty("download", "stage-file-91.pdf");
  });
});
