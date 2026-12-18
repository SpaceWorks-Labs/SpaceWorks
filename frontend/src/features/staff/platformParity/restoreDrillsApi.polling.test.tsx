import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { useDrillReports, useRunDrill } from "./restoreDrillsApi";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);

afterEach(() => { vi.useRealTimers(); request.mockReset(); });

describe("restore drill reports (UX-D)", () => {
  it("keep refreshing after a drill is queued, so its report appears without a reload", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    request.mockImplementation(async (_path, init) => (init?.method === "POST" ? { makerspace_id: 2, archive_id: "a", status: "queued" }
      : { count: 0, next: null, previous: null, results: [] }) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    const { result } = renderHook(() => ({ reports: useDrillReports(1), run: useRunDrill() }), { wrapper });
    await waitFor(() => expect(result.current.reports.isSuccess).toBe(true));
    const reads = () => request.mock.calls.filter(([path, init]) => String(path).startsWith("/admin/platform/restore-drills?") && !init?.method).length;
    const before = reads();
    // Without a queued drill the list does not poll.
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(reads()).toBe(before);
    await act(async () => { await result.current.run.mutateAsync(2); });
    const afterQueue = reads();
    await act(async () => { await vi.advanceTimersByTimeAsync(21_000); });
    expect(reads()).toBeGreaterThanOrEqual(afterQueue + 2);
  });
});
