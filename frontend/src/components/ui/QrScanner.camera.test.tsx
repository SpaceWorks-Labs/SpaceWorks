import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import QrScanner from "./QrScanner";

afterEach(() => { Reflect.deleteProperty(navigator, "mediaDevices"); vi.restoreAllMocks(); });

it("a refused camera moves the focus to Close and offers to try again (screens-06-r3 F4)", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  const stream = { getTracks: () => [], getVideoTracks: () => [] };
  const getUserMedia = vi.fn().mockRejectedValueOnce(new DOMException("no", "NotAllowedError")).mockResolvedValue(stream);
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia } });
  render(<QrScanner onScan={vi.fn()} onClose={vi.fn()} feedback={null} />);
  const close = await screen.findByRole("button", { name: "Close" });
  expect(close).toHaveFocus();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Try again" })); });
  expect(getUserMedia).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
  expect(screen.getByRole("dialog")).toContainElement(document.activeElement as HTMLElement);
});
