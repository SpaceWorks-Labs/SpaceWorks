import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AdminDisplay } from "./api";
import { ScreenLinkBlock } from "./ScreenLinkBlock";

vi.mock("zxing-wasm/writer", () => ({
  setZXingModuleOverrides: vi.fn(),
  writeBarcode: vi.fn(async () => ({ image: new Blob(["png"]) })),
}));
const row = { id: 1, name: "Lobby", panels: ["here_now"], rotation_seconds: 15, announcement: "", claimed_at: "", last_seen_at: null,
  online: true, layout: "playlist", theme: "dark", privacy: "profiles", refresh_seconds: 30, slide_seconds: {}, player_ids: [],
  has_link: true, url: "" } as AdminDisplay;
const issued = "https://spaces.example/display#k=secret";
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("P4-F7: a refused clipboard shows a visible 'Couldn't copy' with no unhandled rejection", async () => {
  const writeText = vi.fn().mockRejectedValue(new Error("denied"));
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  render(<ScreenLinkBlock row={row} url={issued} busy={false} onRotate={() => undefined} />);
  fireEvent.click(screen.getByRole("button", { name: "Copy address" }));
  expect(await screen.findByText(/Couldn't copy/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Copy address" })).toBeInTheDocument();
});

it("P4-F7: Copied resets after a few seconds", async () => {
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  vi.useFakeTimers();
  try {
    render(<ScreenLinkBlock row={row} url={issued} busy={false} onRotate={() => undefined} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Copy address" })); });
    expect(screen.getByRole("button", { name: "Copied" })).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(5000); });
    expect(screen.getByRole("button", { name: "Copy address" })).toBeInTheDocument();
  } finally { vi.useRealTimers(); }
});

it("P4-F8: reopening the QR never shows the revoked image of the last opening", async () => {
  let n = 0;
  const revoked = new Set<string>();
  vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:qr-${++n}`);
  vi.spyOn(URL, "revokeObjectURL").mockImplementation((url) => { revoked.add(url); });
  render(<ScreenLinkBlock row={row} url={issued} busy={false} onRotate={() => undefined} />);
  fireEvent.click(screen.getByRole("button", { name: "Show QR" }));
  await waitFor(() => expect(screen.getByRole("img")).toHaveAttribute("src", "blob:qr-1"));
  fireEvent.click(screen.getByRole("button", { name: "Hide QR" }));
  expect(revoked.has("blob:qr-1")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Show QR" }));
  const img = screen.queryByRole("img");
  if (img) expect(revoked.has(img.getAttribute("src")!)).toBe(false);
  await waitFor(() => expect(screen.getByRole("img")).toHaveAttribute("src", "blob:qr-2"));
});
