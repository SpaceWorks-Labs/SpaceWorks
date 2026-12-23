import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest, memberRequestBlob } from "../../../../lib/api";
import { MyCertificates } from "../MyCertificates";
import { holderKey, type HolderCertificate } from "../certificateApi";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(), memberRequestBlob: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/member/makerspaces/7/certificates/";
const listPath = `${path}?page=1`;
const row: HolderCertificate = { id: 12, event_id: 2, event_title: "Workshop", event_date: "2026-10-01",
  issuer_name: "Lab", kind: "attendee", kind_title: "Attendance", award: "", status: "active",
  issued_at: "2026-10-01T00:00:00Z", revision: 1, serial: "ABCD", verifiable: true, verify_url: "https://test.example/verify", holder_name_public: false };

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("publishes the holder name once and updates the cached certificate", async () => {
  let finish!: (value: HolderCertificate) => void;
  request.mockImplementation(async (_path, init) => init?.method
    ? new Promise(resolve => { finish = resolve; }) : [row]);
  const client = show(<MyCertificates makerspaceId={7} />);
  const toggle = await screen.findByRole("checkbox", { name: /Show my name/ });
  expect(toggle).not.toBeChecked();
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle).toBeDisabled());
  fireEvent.click(toggle);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([
    [path + "12/holder-name/", { method: "POST", body: '{"show":true}' }],
  ]);
  const saved = { ...row, holder_name_public: true };
  finish(saved);
  await waitFor(() => expect(toggle).toBeChecked());
  expect(client.getQueryData([...holderKey(7), 1])).toEqual({ count: 1, results: [saved] });
});

it("only offers preparation before rendering and hides actions when revoked", async () => {
  request.mockResolvedValue([
    { ...row, status: "rendering", verifiable: false },
    { ...row, id: 13, status: "revoked", verifiable: false },
    { ...row, id: 14, status: "failed", verifiable: false },
  ]);
  show(<MyCertificates makerspaceId={7} />);
  expect(await screen.findByRole("button", { name: "Prepare PDF" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Retry preparing" })).toBeEnabled();
  expect(screen.getByText("The organisers withdrew this certificate. Contact them if this looks wrong.")).toBeVisible();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Download image (PNG)" })).toBeNull();
  expect(screen.queryByRole("link", { name: /Add to LinkedIn/ })).toBeNull();
});

it("requests the exact PDF endpoint and reloads the holder list", async () => {
  const hash = window.location.hash;
  request.mockImplementation(async url => url === listPath ? [row] : { url: "#certificate-ready" });
  const invalidate = vi.spyOn(show(<MyCertificates makerspaceId={7} />), "invalidateQueries");
  try {
    fireEvent.click(await screen.findByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(window.location.hash).toBe("#certificate-ready"));
    expect(request.mock.calls).toEqual([
      [listPath], ["/member/makerspaces/7/event-certificates/12/download/"], [listPath],
    ]);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: holderKey(7) });
  } finally {
    window.history.replaceState(null, "", window.location.pathname + window.location.search + hash);
  }
});

it("downloads the PNG and the share image from their distinct routes", async () => {
  request.mockResolvedValue([row]);
  const blob = new Blob(["png"], { type: "image/png" });
  vi.mocked(memberRequestBlob).mockResolvedValue(blob);
  const createObjectURL = vi.fn(() => "blob:certificate");
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = vi.fn();
  });
  const downloads: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { downloads.push(this.download); });
  show(<MyCertificates makerspaceId={7} />);
  const download = await screen.findByRole("button", { name: "Download image (PNG)" });
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(download); });
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  const share = screen.getByRole("button", { name: "Share image" });
  expect(share).toBeEnabled();
  await act(async () => { fireEvent.click(share); });
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  expect(downloads).toEqual(["certificate-ABCD.png", "certificate-ABCD-share.png"]);
  expect(vi.mocked(memberRequestBlob).mock.calls).toEqual([[path + "12/png/"], [path + "12/share-image/"]]);
  expect(createObjectURL.mock.calls).toEqual([[blob], [blob]]);
});

it("keeps the certificate name hidden when the write is concealed", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return [row];
  });
  show(<MyCertificates makerspaceId={7} />);
  const toggle = await screen.findByRole("checkbox", { name: /Show my name/ });
  fireEvent.click(toggle);
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(toggle).not.toBeChecked();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
