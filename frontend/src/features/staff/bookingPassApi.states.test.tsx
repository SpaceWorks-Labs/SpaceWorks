import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { useBookingPassDesigner, usePrintBookingPass } from "./bookingPassApi";

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request, staffRequestBlob: blob }));

beforeEach(() => { request.mockReset(); blob.mockReset(); });
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { invalidate, wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> };
}

it("keeps the saved layout when saving the pass template is refused", async () => {
  const { invalidate, wrapper } = setup();
  request.mockResolvedValueOnce({ version: 2 });
  const { result } = renderHook(() => useBookingPassDesigner(3, 9), { wrapper });
  await waitFor(() => expect(result.current.query.isSuccess).toBe(true));
  request.mockRejectedValueOnce(new Error("Template overflows the page"));
  await act(async () => { await result.current.save.mutateAsync({ version: 2 } as never).catch(() => undefined); });
  await waitFor(() => expect(result.current.save.error?.message).toBe("Template overflows the page"));
  expect(invalidate).not.toHaveBeenCalled();
});

it("renders a preview from the unsaved template without saving or invalidating", async () => {
  const { invalidate, wrapper } = setup();
  request.mockResolvedValueOnce({ version: 2 });
  blob.mockResolvedValue(new Blob(["pdf"]));
  const { result } = renderHook(() => useBookingPassDesigner(3, 9), { wrapper });
  await waitFor(() => expect(result.current.query.isSuccess).toBe(true));
  await act(() => result.current.preview.mutateAsync({ version: 3 } as never));
  expect(blob).toHaveBeenCalledWith("/admin/spaces/9/pass-preview/", { method: "POST", body: '{"version":3}' });
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows the load failure instead of an empty designer when the template cannot be read", async () => {
  const { wrapper } = setup();
  request.mockRejectedValue(new Error("No permission"));
  const { result } = renderHook(() => useBookingPassDesigner(3, 9), { wrapper });
  await waitFor(() => expect(result.current.query.isError).toBe(true));
  await waitFor(() => expect(result.current.query.error?.message).toBe("No permission"));
});

it("downloads nothing when printing a pass is refused after the arrival was reversed", async () => {
  const { wrapper } = setup();
  const create = vi.fn(() => "blob:pass");
  vi.stubGlobal("URL", { createObjectURL: create, revokeObjectURL: vi.fn() });
  blob.mockRejectedValue(new Error("Arrival reversed"));
  const { result } = renderHook(() => usePrintBookingPass(9, 12), { wrapper });
  try {
    await act(async () => { await result.current.mutateAsync().catch(() => undefined); });
    await waitFor(() => expect(result.current.error?.message).toBe("Arrival reversed"));
    expect(create).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); }
});
