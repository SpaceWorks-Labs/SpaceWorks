import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("redeems the ticket with CORS and hands the attachment stream to one browser navigation", async () => {
  const scope = "https://site.example.test/assets/report-attachment/";
  const attachment = `${scope}96ff5224-7a9b-407f-a943-c440f6563df7`;
  const action = "https://api.example.test/api/v1/admin/reports/recently-added/export/jobs/id/download";
  const listeners = new Map<string, (event: unknown) => void>();
  const addEventListener = (type: string, listener: (event: unknown) => void) => listeners.set(type, listener);
  vi.stubGlobal("self", { registration: { scope }, addEventListener, setTimeout, clearTimeout });
  const upstream = new Response(new ReadableStream(), {
    headers: { "Content-Disposition": 'attachment; filename="report.csv"' },
  });
  const blob = vi.spyOn(upstream, "blob");
  const fetch = vi.fn().mockResolvedValue(upstream);
  vi.stubGlobal("fetch", fetch);
  await import("./reportExportDownloadWorker");

  const respondWith = vi.fn();
  const navigate = { request: { url: attachment, method: "GET", mode: "navigate" }, respondWith };
  const close = vi.fn();
  const postMessage = vi.fn(({ status }) => {
    expect(status).toBe(200);
    listeners.get("fetch")?.(navigate);
  });
  const waitUntil = vi.fn();
  listeners.get("message")?.({
    data: { attachment, action, ticket: "only-once", filename: "report.csv" },
    ports: [{ postMessage, close }],
    waitUntil,
  });
  await waitUntil.mock.calls[0][0];

  expect(fetch).toHaveBeenCalledExactlyOnceWith(action, expect.objectContaining({
    method: "POST", body: new URLSearchParams({ ticket: "only-once" }), credentials: "omit", redirect: "error",
  }));
  expect(respondWith).toHaveBeenCalledOnce();
  const response = respondWith.mock.calls[0][0] as Response;
  expect(response.headers.get("Content-Disposition")).toBe('attachment; filename="report.csv"');
  expect(response.body).toBe(upstream.body);
  expect(blob).not.toHaveBeenCalled();
  expect(close).toHaveBeenCalledOnce();
  listeners.get("fetch")?.(navigate);
  expect(respondWith).toHaveBeenCalledOnce();
});
