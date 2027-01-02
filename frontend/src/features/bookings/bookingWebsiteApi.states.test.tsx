import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useBookingWebsiteMutation } from "./bookingWebsiteApi";
import type { BookingWebsite } from "./bookingWebsiteTypes";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));

const page: BookingWebsite = { revision: 4, released: false, sections: [{ kind: "faq", slug: "a", title: "A", body: "b", url: "", visibility: "draft", position: 1, asset_id: null, image_url: "x" }] };
beforeEach(() => { request.mockReset(); request.mockResolvedValue({}); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("saves page content at its revision, dropping the read-only image fields, and refreshes the public caches", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useBookingWebsiteMutation(3, 9), { wrapper });
  await act(() => result.current.mutateAsync({ page }));
  const [path, options] = request.mock.calls[0];
  expect(path).toBe("/admin/spaces/9/website/");
  expect(options.method).toBe("PUT");
  expect(JSON.parse(options.body)).toEqual({ revision: 4, sections: [{ kind: "faq", slug: "a", title: "A", body: "b", url: "", visibility: "draft", position: 1, asset_id: null }] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-website", 3, 9] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-booking-resource"] });
});

it("releases or unreleases at the revision the editor saw", async () => {
  const { wrapper } = setup();
  const { result } = renderHook(() => useBookingWebsiteMutation(3, 9), { wrapper });
  await act(() => result.current.mutateAsync({ released: true, revision: 4 }));
  expect(request).toHaveBeenCalledWith("/admin/spaces/9/website/release/", { method: "POST", body: '{"released":true,"revision":4}' });
});

it("uploads an image as form data and removes one by id", async () => {
  const { wrapper } = setup();
  const { result } = renderHook(() => useBookingWebsiteMutation(3, 9), { wrapper });
  const form = new FormData();
  await act(() => result.current.mutateAsync({ asset: form }));
  await act(() => result.current.mutateAsync({ remove: 7 }));
  expect(request).toHaveBeenNthCalledWith(1, "/admin/spaces/9/website/assets/", { method: "POST", body: form });
  expect(request).toHaveBeenNthCalledWith(2, "/admin/spaces/9/website/assets/7/", { method: "DELETE" });
});

it("surfaces a stale-revision refusal and refreshes nothing", async () => {
  const { invalidate, wrapper } = setup();
  request.mockRejectedValue(Object.assign(new Error("Someone else saved first"), { status: 409 }));
  const { result } = renderHook(() => useBookingWebsiteMutation(3, 9), { wrapper });
  await act(async () => { await result.current.mutateAsync({ page }).catch(() => undefined); });
  await waitFor(() => expect(result.current.error?.message).toBe("Someone else saved first"));
  expect(invalidate).not.toHaveBeenCalled();
});
