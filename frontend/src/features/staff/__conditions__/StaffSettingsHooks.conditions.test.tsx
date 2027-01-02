import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { analyticsKeys, useAnalyticsLogin, useUpdateAnalyticsConnection } from "../analytics/analyticsApi";
import { type WebTelemetryConfig, useWebTelemetry } from "../analytics/telemetryApi";
import { bookingStaffGrantKeys, useBookingStaffGrantActions } from "../bookingStaffGrantsApi";
import { evidenceRetentionKeys, useUpdateEvidenceRetention } from "../evidenceRetentionApi";
import { SpacePhotosSection } from "../SpacePhotosSection";
import { spacePhotoKey, useSpacePhotoMutations } from "../spacePhotosApi";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn<typeof staffRequest>(),
}));

const request = vi.mocked(staffRequest);
const scope = { kind: "space", makerspaceId: 7 } as const;
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." });
const galleryPath = "/admin/spaces/5/photos/";

function harness() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { wrapper, invalidate };
}

beforeEach(() => { request.mockReset(); });
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

it("sends the scoped Metabase patch and login actions and invalidates analytics and audit", async () => {
  request.mockResolvedValue({});
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => ({ save: useUpdateAnalyticsConnection(scope), login: useAnalyticsLogin(scope) }), { wrapper });
  await act(async () => { await result.current.save.mutateAsync({ show_member_details: false }); });
  await act(async () => { await result.current.login.rotate.mutateAsync(); });
  await act(async () => { await result.current.login.revoke.mutateAsync(); });
  expect(request.mock.calls).toEqual([
    ["/admin/makerspaces/7/metabase/connection", { method: "PATCH", body: '{"show_member_details":false}' }],
    ["/admin/makerspaces/7/metabase/login/rotate", { method: "POST" }],
    ["/admin/makerspaces/7/metabase/login", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 3 }, () => [
    [{ queryKey: analyticsKeys.all(scope) }], [{ queryKey: ["audit"] }],
  ]).flat());
});

const config: WebTelemetryConfig = {
  pageview: { provider: "none", site_id: "", endpoint: "" }, replay: { provider: "none", site_id: "", endpoint: "" },
  diagnostics: { sentry: { enabled: false, dsn: "", sample_rate: 0 }, firebase_performance: { enabled: false, sample_rate: 0 } },
  firebase: { api_key: "", auth_domain: "", project_id: "", app_id: "", messaging_sender_id: "", measurement_id: "", vapid_public_key: "" },
};

it("saves the telemetry envelope and refreshes that scope and audit", async () => {
  const next: WebTelemetryConfig = { ...config, pageview: { provider: "ga4", site_id: "G-12345", endpoint: "" } };
  request.mockImplementation(async (_path, options) => ({ config: options?.method === "PATCH" ? next : config }));
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useWebTelemetry(scope), { wrapper });
  await act(async () => { await result.current.save.mutateAsync(next); });
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([
    ["/admin/makerspaces/7/telemetry", { method: "PATCH", body: JSON.stringify({ config: next }) }],
  ]);
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ["web-telemetry", 7] }], [{ queryKey: ["audit"] }]]);
});

it.each([
  [permission, 403, "permission_denied"],
  [new StructuredApiError(404, { code: "module_disabled", detail: "analytics is turned off for this makerspace." }), 404, "module_disabled"],
] as const)("preserves telemetry refusal %s %s without invalidating cached settings", async (error, status, code) => {
  request.mockImplementation(async (_path, options) => {
    if (options?.method === "PATCH") throw error;
    return { config };
  });
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useWebTelemetry(scope), { wrapper });
  await act(async () => { await expect(result.current.save.mutateAsync(config)).rejects.toMatchObject({ status, code }); });
  expect(invalidate).not.toHaveBeenCalled();
});

it("revokes a booking helper invitation and invalidates the resource and accessible lists", async () => {
  request.mockResolvedValue({});
  const { wrapper, invalidate } = harness();
  const target = { id: 5 };
  const { result } = renderHook(() => useBookingStaffGrantActions(target), { wrapper });
  await act(async () => { await result.current.revokeInvite.mutateAsync(12); });
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/booking-staff-invites/12/revoke/", { method: "POST", body: "{}" });
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: bookingStaffGrantKeys.resource(target) }], [{ queryKey: bookingStaffGrantKeys.accessible }],
    [{ queryKey: ["booking-space", 5] }],
  ]);
});

it("refreshes retention, preview and audit on success and keeps them unchanged on a refused patch", async () => {
  request.mockResolvedValueOnce({}).mockRejectedValueOnce(permission);
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useUpdateEvidenceRetention(7), { wrapper });
  await act(async () => { await result.current.mutateAsync({ abandoned_upload_retention_days: 40 }); });
  await act(async () => { await expect(result.current.mutateAsync({ object_retention_days: null })).rejects.toMatchObject({
    status: 403, code: "permission_denied",
  }); });
  expect(request.mock.calls).toEqual([
    ["/admin/makerspaces/7/evidence-retention", { method: "PATCH", body: '{"abandoned_upload_retention_days":40}' }],
    ["/admin/makerspaces/7/evidence-retention", { method: "PATCH", body: '{"object_retention_days":null}' }],
  ]);
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: evidenceRetentionKeys.policy(7) }], [{ queryKey: ["evidence-retention", 7, "preview"] }], [{ queryKey: ["audit"] }],
  ]);
});

it("uploads the place photo to staging before attaching and refreshes public projections", async () => {
  const file = new File(["photo"], "entrance.png", { type: "image/png" });
  const key = "booking-spaces/5/entrance.png";
  const url = "https://storage.example/staging/entrance.png";
  const transport = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 200 }));
  vi.stubGlobal("fetch", transport);
  // Uploads go only to a configured storage origin (line-web-02-r2 F2).
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example");
  request.mockImplementation(async path => {
    if (path.endsWith("/presign/")) return { object_key: key, upload: { url, method: "PUT", headers: { "Content-Type": "image/png" } } };
    expect(transport).toHaveBeenCalledExactlyOnceWith(url, { method: "PUT", body: file, headers: { "Content-Type": "image/png" },
      credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
    return {};
  });
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useSpacePhotoMutations(5), { wrapper });
  await act(async () => { await result.current.upload.mutateAsync(file); });
  expect(request.mock.calls).toEqual([
    [`${galleryPath}presign/`, { method: "POST", body: '{"filename":"entrance.png","content_type":"image/png","size":5}' }],
    [galleryPath, { method: "POST", body: JSON.stringify({ object_key: key }) }],
  ]);
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: spacePhotoKey(5) }], [{ queryKey: ["public-spaces"] }], [{ queryKey: ["public-booking-resource"] }],
    [{ queryKey: ["booking-discover"] }], [{ queryKey: ["public-event-venue"] }],
  ]);
});

it("updates the caption and order and removes the selected place photo", async () => {
  request.mockResolvedValue({});
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useSpacePhotoMutations(5), { wrapper });
  await act(async () => { await result.current.caption.mutateAsync({ id: 8, caption: "Entrance" }); });
  await act(async () => { await result.current.reorder.mutateAsync([9, 8]); });
  await act(async () => { await result.current.remove.mutateAsync(8); });
  expect(request.mock.calls).toEqual([
    [`${galleryPath}8/`, { method: "PATCH", body: '{"caption":"Entrance"}' }],
    [`${galleryPath}order/`, { method: "PUT", body: '{"order":[9,8]}' }],
    [`${galleryPath}8/`, { method: "DELETE", body: undefined }],
  ]);
  expect(invalidate.mock.calls.filter(([filter]) => filter?.queryKey?.[0] === "booking-space")).toEqual(
    Array.from({ length: 3 }, () => [{ queryKey: spacePhotoKey(5) }]),
  );
});

it("cancels place-photo removal before any write and makes read-only galleries inert", async () => {
  const list = { max_photos: 6, can_edit: true, results: [{ id: 8, url: "/pic.jpg", caption: "Entrance", position: 1, size_bytes: 5, created_at: "2026-11-01" }] };
  request.mockResolvedValue(list);
  const { wrapper } = harness();
  const view = render(<SpacePhotosSection spaceId={5} active />, { wrapper });
  fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
  const dialog = screen.getByRole("dialog", { name: "Remove photo" });
  expect(dialog).toHaveAccessibleDescription("The photo disappears from every booking and event page straight away.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[galleryPath]]);
  view.rerender(<SpacePhotosSection spaceId={5} active={false} />);
  expect(screen.getByText("Reactivate the space to change its photos.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
  expect(screen.getByLabelText("Caption for photo 1")).toBeDisabled();
});

it("preserves a concealed place photo refusal and refreshes the gallery", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useSpacePhotoMutations(5), { wrapper });
  await act(async () => { await expect(result.current.remove.mutateAsync(8)).rejects.toMatchObject({
    status: 404, code: "not_found", message: "This item doesn't exist or you can't access it.",
  }); });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: spacePhotoKey(5) });
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action."],
  [404, "module_disabled", "analytics is turned off for this makerspace."],
  [409, "analytics_login_missing", "There is no login to rotate; create one first."],
] as const)("preserves Metabase refusal %s %s and does not refresh a failed write", async (status, code, detail) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { wrapper, invalidate } = harness();
  const { result } = renderHook(() => useAnalyticsLogin(scope), { wrapper });
  await act(async () => { await expect(result.current.rotate.mutateAsync()).rejects.toMatchObject({ status, code, message: detail }); });
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/makerspaces/7/metabase/login/rotate", { method: "POST" });
  expect(invalidate).not.toHaveBeenCalled();
});
