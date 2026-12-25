import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { PhotoPicker } from "../../../../components/photo-crop/PhotoPicker";
import { memberRequest, StructuredApiError } from "../../../../lib/api";
import { CardPhotoSection } from "../CardPhotoSection";
import type { MyCard } from "../api";

vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(),
  memberRequest: vi.fn<typeof memberRequest>(),
}));
vi.mock("../../../../components/photo-crop/PhotoPicker", () => ({ PhotoPicker: ({ chooseLabel, onPhoto, disabled, busy }: ComponentProps<typeof PhotoPicker>) =>
  <button type="button" disabled={disabled || busy} onClick={() => onPhoto(new Blob(["photo"], { type: "image/jpeg" }))}>{chooseLabel}</button>,
}));
vi.mock("../PhotoCleanup", () => ({ PhotoCleanup: () => null }));
vi.mock("../../../cardEraser/CutoutPanel", () => ({ CutoutPanel: () => null }));

const card: MyCard = { id: 9, kind: "programme_card", makerspace_id: 2, issuer: "Makers Guild", title: "Student ID", name: "Priya Raman",
  number: "ID-0001", label: "Student", valid_until: "", status: "valid", has_back: false, check_url: "", photo_request_open: false, wallet_platforms: [],
  email_available: false, qr_image: null, photo_set: false, photo_cleanup_available: false, photo_aspect: 0.8 };
const path = "/member/cards/programme_card/9/photo";

afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

it("retries a consented wallet photo after storage failure and withholds Retry after attach is refused", async () => {
  const request = vi.mocked(memberRequest);
  request.mockReset();
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") return { object_key: "card-photos/9/new.jpg", method: "PUT", url: "https://storage.example/staging/9/new.jpg" };
    throw new StructuredApiError(403, { code: "permission_denied", detail: "You cannot change this card photo." });
  });
  const storage = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(null, { status: 503 })).mockResolvedValueOnce(new Response(null, { status: 200 }));
  vi.stubGlobal("fetch", storage);
  // Uploads go only to a configured storage origin (line-web-02-r2 F2).
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example");
  const cache = new QueryClient();
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  render(<QueryClientProvider client={cache}><CardPhotoSection card={card} /></QueryClientProvider>);
  const choose = screen.getByRole("button", { name: "Choose a photo" });
  expect(choose).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: "I agree my photo is stored privately and printed on this card." }));
  fireEvent.click(choose);
  expect(await screen.findByText("Upload failed (503)")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("You cannot change this card photo.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  const presign = [path, { method: "POST", body: '{"content_type":"image/jpeg","size":5}' }];
  expect(request.mock.calls).toEqual([presign, presign,
    [path, { method: "PUT", body: '{"object_key":"card-photos/9/new.jpg","consent":true,"consent_version":"2026-12","consent_locale":"en"}' }],
  ]);
  expect(storage).toHaveBeenCalledTimes(2);
  expect(storage.mock.calls[1]).toEqual(storage.mock.calls[0]);
  expect(invalidate).not.toHaveBeenCalled();
});
