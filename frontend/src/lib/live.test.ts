import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { connectLiveUpdates, FALLBACK_BATCH, keyMatchesKind, parseSseChunk, STREAM_RETRY_MS } from "./live";

vi.mock("./api/client", () => ({
  API_V1_URL: "http://api.test/api/v1",
  authHeaders: () => ({ Authorization: "Bearer test-token" }),
  getAccessToken: () => "test-token",
}));

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)));
      controller.close();
    },
  });
}

describe("parseSseChunk", () => {
  it("splits complete events and keeps the partial tail", () => {
    const { events, rest } = parseSseChunk('retry: 5000\n\nevent: change\ndata: {"kind":"a"}\n\ndata: {"ki');
    expect(events).toEqual(['{"kind":"a"}']);
    expect(rest).toBe('data: {"ki');
  });
  it("ignores comments and joins multi-line data", () => {
    const { events } = parseSseChunk(": keep-alive\n\ndata: one\ndata: two\n\n");
    expect(events).toEqual(["one\ntwo"]);
  });
});

describe("keyMatchesKind", () => {
  it.each(["inventory.created", "staff.invited", "makerspace.updated", "makerspace.capabilities_changed"])("refreshes setup progress after %s", kind => {
    expect(keyMatchesKind(["setup-state", 7], kind)).toBe(true);
  });
  it("maps request changes onto request, loan and inventory keys but not machines", () => {
    expect(keyMatchesKind(["pending-requests", 3], "request.accepted")).toBe(true);
    expect(keyMatchesKind(["direct-loans", 3], "request.issued")).toBe(true);
    expect(keyMatchesKind(["machines", 3], "request.issued")).toBe(false);
  });
  it("maps machine changes onto machine keys only", () => {
    expect(keyMatchesKind(["machines", 3], "machine_service.completed")).toBe(true);
    expect(keyMatchesKind(["pending-requests", 3], "machine_service.completed")).toBe(false);
  });
  it("invalidates audit-explorer keys for every kind without losing domain hints", () => {
    expect(keyMatchesKind(["audit", { page: 1 }], "request.accepted")).toBe(true);
    expect(keyMatchesKind(["audit", { page: 1 }], "machine_service.completed")).toBe(true);
    expect(keyMatchesKind(["audit-verification", 4], "audit.verification_finished")).toBe(true);
    expect(keyMatchesKind(["audit", 1], "totally.new")).toBe(true);
    expect(keyMatchesKind(["pending-requests", 3], "request.accepted")).toBe(true);
    expect(keyMatchesKind(["machines", 3], "request.accepted")).toBe(false);
  });
  it("invalidates everything for an unknown kind", () => {
    expect(keyMatchesKind(["anything"], "totally.new")).toBe(true);
    expect(keyMatchesKind(["setup-state", 7], "totally.new")).toBe(true);
  });
});

describe("connectLiveUpdates", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("invalidates matching queries once per burst and sends the bearer token", async () => {
    const queryClient = new QueryClient();
    const invalidate = vi.spyOn(queryClient, "invalidateQueries").mockResolvedValue();
    const fetchImpl = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
      return new Response(
        streamOf([
          'retry: 5000\n\nevent: change\ndata: {"kind":"request.accepted","makerspace_id":1,"target_type":"hardware_requests.hardwarerequest","target_id":"9","actor_id":2,"ts":"t"}\n\n',
          'event: change\ndata: {"kind":"request.issued","makerspace_id":1,"target_type":"x","target_id":"9","actor_id":2,"ts":"t"}\n\n',
        ]),
        { status: 200, headers: { "Content-Type": "text/event-stream" } },
      );
    });
    const stop = connectLiveUpdates(queryClient, { fetchImpl: fetchImpl as typeof fetch, debounceMs: 50, maxBackoffMs: 1000 });
    await vi.advanceTimersByTimeAsync(10);
    await vi.advanceTimersByTimeAsync(100);
    expect(invalidate).toHaveBeenCalledTimes(1);
    const predicate = (invalidate.mock.calls[0][0] as unknown as { predicate: (q: { queryKey: unknown[] }) => boolean }).predicate;
    expect(predicate({ queryKey: ["pending-requests", 1] })).toBe(true);
    expect(predicate({ queryKey: ["machines", 1] })).toBe(false);
    stop();
  });

  it("stops without retrying on 401 or 503", async () => {
    const queryClient = new QueryClient();
    const fetchImpl = vi.fn(async () => new Response("", { status: 503 }));
    const stop = connectLiveUpdates(queryClient, { fetchImpl: fetchImpl as unknown as typeof fetch });
    await vi.advanceTimersByTimeAsync(10);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    stop();
  });

  // backend-B09-r6 F3: where the stream answers 503 an open list still updates.
  async function watchLists(count: number) {
    const queryClient = new QueryClient();
    const fetches = vi.fn(async () => "row");
    const unsubscribe = Array.from({ length: count }, (_, index) =>
      new QueryObserver(queryClient, { queryKey: ["list", index], queryFn: fetches, staleTime: 30_000 }).subscribe(() => {}));
    await vi.advanceTimersByTimeAsync(10);
    fetches.mockClear();
    return { queryClient, fetches, close: () => unsubscribe.forEach((stop) => stop()) };
  }

  it("polls the lists on screen after a 503, a handful a minute, until it is stopped", async () => {
    const { queryClient, fetches, close } = await watchLists(FALLBACK_BATCH + 4);
    const fetchImpl = vi.fn(async () => new Response("", { status: 503 }));
    const stop = connectLiveUpdates(queryClient, { fetchImpl: fetchImpl as unknown as typeof fetch });
    await vi.advanceTimersByTimeAsync(50_000);
    expect(fetches).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(11_000);
    expect(fetches).toHaveBeenCalledTimes(FALLBACK_BATCH);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetches).toHaveBeenCalledTimes(FALLBACK_BATCH * 2); // the four left over are the oldest now
    await vi.advanceTimersByTimeAsync(STREAM_RETRY_MS);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    stop();
    fetches.mockClear();
    await vi.advanceTimersByTimeAsync(180_000);
    expect(fetches).not.toHaveBeenCalled();
    close();
  });

  it("does not poll while the page is hidden", async () => {
    const { queryClient, fetches, close } = await watchLists(1);
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    const fetchImpl = vi.fn(async () => new Response("", { status: 503 }));
    const stop = connectLiveUpdates(queryClient, { fetchImpl: fetchImpl as unknown as typeof fetch });
    await vi.advanceTimersByTimeAsync(180_000);
    expect(fetches).not.toHaveBeenCalled();
    stop();
    visibility.mockRestore();
    close();
  });

  it("reconnects with backoff after a dropped stream", async () => {
    const queryClient = new QueryClient();
    vi.spyOn(queryClient, "invalidateQueries").mockResolvedValue();
    const fetchImpl = vi.fn(async () => new Response(streamOf(["retry: 5000\n\n"]), { status: 200 }));
    const stop = connectLiveUpdates(queryClient, { fetchImpl: fetchImpl as unknown as typeof fetch, maxBackoffMs: 4000 });
    await vi.advanceTimersByTimeAsync(10);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1100);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(2100);
    expect(fetchImpl).toHaveBeenCalledTimes(3);
    stop();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(fetchImpl).toHaveBeenCalledTimes(3);
  });
});
