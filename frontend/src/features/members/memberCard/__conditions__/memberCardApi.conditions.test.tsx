import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest, memberRequestBlob } from "../../../../lib/api";
import { MemberCardPanel } from "../../MemberCardPanel";
import { memberCardKey, useDeleteCardPhoto } from "../api";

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

const path = "/member/makerspaces/7/member-card";
const card = { id: 4, printed_name: "Ada", card_number: "0004", is_active: true, qr_active: false,
  issued_at: "2026-10-01T00:00:00Z", print_count: 0, photo_set: false, photo_consent_at: null };

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("removes the card photo and invalidates the member card", async () => {
  request.mockResolvedValue({ photo_set: false });
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const { result } = renderHook(() => useDeleteCardPhoto(7), {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  await act(async () => { await result.current.mutateAsync(); });
  expect(request.mock.calls).toEqual([[path + "/photo", { method: "DELETE" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: memberCardKey(7) });
});

it("opens the authenticated watermarked preview once", async () => {
  request.mockImplementation(async (url) => url === path ? card : {});
  const blob = new Blob(["PDF"], { type: "application/pdf" });
  let finish!: (value: Blob) => void;
  vi.mocked(memberRequestBlob).mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const createObjectURL = vi.fn(() => "blob:preview");
  vi.stubGlobal("URL", class extends URL { static createObjectURL = createObjectURL; });
  // The tab opens blank inside the click (so a pop-up blocker allows it), loses its opener, then loads the PDF.
  const tab = { opener: window as Window | null, closed: false, location: { replace: vi.fn() }, close: vi.fn() };
  const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
  show(<MemberCardPanel makerspaceId={7} features={[]} />);
  fireEvent.click(await screen.findByRole("button", { name: "Preview card (PDF)" }));
  const pending = await screen.findByRole("button", { name: "Preparing…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(vi.mocked(memberRequestBlob).mock.calls).toEqual([[path + "/preview.pdf"]]);
  finish(blob);
  await waitFor(() => expect(tab.location.replace).toHaveBeenCalledExactlyOnceWith("blob:preview"));
  expect(open).toHaveBeenCalledExactlyOnceWith("about:blank", "_blank");
  expect(tab.opener).toBeNull();
  expect(tab.close).not.toHaveBeenCalled();
  expect(createObjectURL).toHaveBeenCalledExactlyOnceWith(blob);
});

it("keeps a proposed card name when a missing card refuses the write", async () => {
  request.mockImplementation(async (url, init) => {
    if (init?.method === "PATCH") throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return url === path ? card : {};
  });
  show(<MemberCardPanel makerspaceId={7} features={[]} />);
  const name = await screen.findByLabelText("Name printed on the card");
  fireEvent.change(name, { target: { value: "Ada Maker" } });
  fireEvent.click(screen.getByRole("button", { name: "Save name" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(name).toHaveValue("Ada Maker");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenCalledWith(path, { method: "PATCH", body: '{"printed_name":"Ada Maker"}' });
});
