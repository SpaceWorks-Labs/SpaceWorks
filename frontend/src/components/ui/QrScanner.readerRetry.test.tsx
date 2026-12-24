import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const reader = vi.hoisted(() => ({ failNext: true }));
vi.mock("zxing-wasm/reader", () => ({
  setZXingModuleOverrides: () => { if (reader.failNext) { reader.failNext = false; throw new Error("network"); } },
  readBarcodesFromImageData: async () => [{ text: "CODE-7" }],
}));

import QrScanner from "./QrScanner";

const restore: (() => void)[] = [];
function define(target: object, name: string, descriptor: PropertyDescriptor) {
  const previous = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, ...descriptor });
  restore.push(() => { if (previous) Object.defineProperty(target, name, previous); else Reflect.deleteProperty(target, name); });
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  define(navigator, "mediaDevices", { value: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) } });
  define(HTMLMediaElement.prototype, "readyState", { get: () => 4 });
  define(HTMLMediaElement.prototype, "srcObject", { value: null, writable: true });
  define(HTMLMediaElement.prototype, "play", { value: async () => undefined });
  define(HTMLVideoElement.prototype, "videoWidth", { get: () => 4 });
  define(HTMLVideoElement.prototype, "videoHeight", { get: () => 4 });
  define(HTMLCanvasElement.prototype, "getContext", { value: () => ({ drawImage: () => undefined, getImageData: () => ({}) }) });
});
afterEach(() => { restore.splice(0).reverse().forEach(undo => undo()); vi.restoreAllMocks(); vi.useRealTimers(); });
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("r2 F10: after one failed reader download, opening the scanner again reads a code", async () => {
  const first = render(<QrScanner onScan={vi.fn()} onClose={vi.fn()} feedback={null} />);
  await wait(2000);
  expect(screen.getByText("QR scanner could not start.")).toBeInTheDocument();
  first.unmount();
  const onScan = vi.fn();
  render(<QrScanner onScan={onScan} onClose={vi.fn()} feedback={null} />);
  await wait(2000);
  expect(onScan).toHaveBeenCalledWith("CODE-7");
});
