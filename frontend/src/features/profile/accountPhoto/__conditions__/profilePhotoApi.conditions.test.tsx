import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { memberCardKey } from "../../../members/memberCard/api";
import { UseProfilePhoto } from "../../../members/memberCard/UseProfilePhoto";
import { profilePhotoKey, useUploadProfilePhoto } from "../profilePhotoApi";
import { ProfilePhotoPanel } from "../ProfilePhotoPanel";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example.invalid"); });

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({
  ...await original<typeof import("../../../../lib/api")>(), memberRequest: request,
}));
const path = "/member/profile-photo";
const object_key = "staging/account/fake-photo";
const url = "https://storage.example.invalid/photo";
const empty = { has_photo: false, url: null, consent_at: null, consent_version: "", updated_at: null, width_px: 0, height_px: 0, crop: null };
const photo = { ...empty, has_photo: true, url: "https://images.example.invalid/photo", width_px: 256, height_px: 256 };
function fixture() {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, wrapper };
}
beforeEach(() => { request.mockReset(); });
afterEach(() => vi.unstubAllGlobals());

it("presigns the file, uploads directly to staging and finalizes consent into the private cache", async () => {
  const { client, wrapper } = fixture();
  const file = new File(["fake-image"], "picture.png", { type: "image/png" });
  const box = { x: 0, y: 0, width: 1, height: 1 };
  request.mockResolvedValueOnce({ object_key, url, method: "PUT", headers: { "Content-Type": "image/png" } }).mockResolvedValueOnce(photo);
  const storage = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", storage);
  const { result } = renderHook(useUploadProfilePhoto, { wrapper });
  await act(async () => { await result.current.mutateAsync({ file, box }); });
  expect(request.mock.calls).toEqual([
    [path, { method: "POST", body: JSON.stringify({ content_type: "image/png", size: file.size }) }],
    [path, { method: "PUT", body: JSON.stringify({ object_key, consent: true, consent_version: "2026-12", consent_locale: "en", crop: box }) }],
  ]);
  expect(storage).toHaveBeenCalledExactlyOnceWith(url, { method: "PUT", body: file, headers: { "Content-Type": "image/png" }, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
  expect(client.getQueryData(profilePhotoKey)).toEqual(photo);
});

it("keeps the previous photo and skips finalization when object storage fails", async () => {
  const { client, wrapper } = fixture();
  client.setQueryData(profilePhotoKey, photo);
  request.mockResolvedValueOnce({ object_key, url, fields: { key: object_key } });
  const storage = vi.fn().mockResolvedValue(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", storage);
  const { result } = renderHook(useUploadProfilePhoto, { wrapper });
  await act(async () => {
    await expect(result.current.mutateAsync({ file: new File(["fake"], "picture.png", { type: "image/png" }) })).rejects.toThrow("Storage upload failed (503)");
  });
  expect(storage).toHaveBeenCalledExactlyOnceWith(url, { method: "POST", body: expect.any(FormData), credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
  expect(request).toHaveBeenCalledOnce();
  expect(client.getQueryData(profilePhotoKey)).toEqual(photo);
});

it("requires independent card consent and invalidates only that card after one copy", async () => {
  let complete!: (value: object) => void;
  request.mockResolvedValueOnce(photo).mockReturnValueOnce(new Promise<object>(resolve => { complete = resolve; }));
  const { client, wrapper } = fixture();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<UseProfilePhoto makerspaceId={5} />, { wrapper });
  const copy = await screen.findByRole("button", { name: "Use my profile photo for my card" });
  expect(copy).toBeDisabled();
  fireEvent.click(copy);
  expect(request.mock.calls).toEqual([[path]]);
  fireEvent.click(screen.getByRole("checkbox", { name: /I agree to this photo being stored privately on my member card/ }));
  fireEvent.click(copy);
  const pending = await screen.findByRole("button", { name: /Copying/ });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls).toEqual([[path], ["/member/makerspaces/5/member-card/photo/from-profile", {
    method: "POST", body: '{"consent":true,"consent_version":"2026-12","consent_locale":"en"}',
  }]]);
  complete({});
  expect(await screen.findByText("Your card now has a copy of your profile photo.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: memberCardKey(5) });
});

it("shows the personal-account refusal without retrying the profile photo read", async () => {
  const detail = "This operation requires a personal account.";
  request.mockRejectedValueOnce(apiError(403, { code: "member_account_required", detail }));
  const { wrapper } = fixture();
  render(<ProfilePhotoPanel />, { wrapper });
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[path]]);
});

it("writes the empty removal response into the private photo cache", async () => {
  const { client, wrapper } = fixture();
  request.mockImplementation(async (url: string, init?: RequestInit) => {
    if (url !== path) throw new Error(`Unexpected photo request: ${url}`);
    return init?.method === "DELETE" ? empty : photo;
  });
  render(<ProfilePhotoPanel />, { wrapper });
  fireEvent.click(await screen.findByRole("button", { name: "Remove photo" }));
  const dialog = screen.getByRole("dialog", { name: "Remove profile photo?" });
  expect(request.mock.calls).toEqual([[path]]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove photo" }));
  await waitFor(() => expect(client.getQueryData(profilePhotoKey)).toEqual(empty));
  expect(request.mock.calls).toEqual([[path], [path, { method: "DELETE" }]]);
});

it("removes the copy action when the membership module is off", async () => {
  request.mockResolvedValueOnce(photo).mockRejectedValueOnce(apiError(404, {
    code: "module_disabled", detail: "membership is turned off for this makerspace.", module: "membership",
  }));
  const { client, wrapper } = fixture();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<UseProfilePhoto makerspaceId={5} />, { wrapper });
  const copy = await screen.findByRole("button", { name: "Use my profile photo for my card" });
  fireEvent.click(screen.getByRole("checkbox", { name: /I agree to this photo being stored privately on my member card/ }));
  fireEvent.click(copy);
  expect(await screen.findByText("This makerspace does not copy profile photos onto cards.")).toBeVisible();
  expect(screen.queryByRole("button", { name: /Use my profile photo|Retry/ })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});
