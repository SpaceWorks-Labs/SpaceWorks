import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import QrScanner from "./QrScanner";

let inView = "";
const restore: (() => void)[] = [];
function define(target: object, name: string, descriptor: PropertyDescriptor) {
  const previous = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, ...descriptor });
  restore.push(() => { if (previous) Object.defineProperty(target, name, previous); else Reflect.deleteProperty(target, name); });
}
beforeEach(() => {
  vi.useFakeTimers();
  define(navigator, "mediaDevices", { value: { getUserMedia: async () => ({ getTracks: () => [], getVideoTracks: () => [] }) } });
  define(HTMLMediaElement.prototype, "readyState", { get: () => 4 });
  define(HTMLMediaElement.prototype, "srcObject", { value: null, writable: true });
  define(HTMLMediaElement.prototype, "play", { value: async () => undefined });
  define(window, "BarcodeDetector", { value: class { async detect() { return inView ? [{ rawValue: inView }] : []; } } });
});
afterEach(() => { restore.splice(0).reverse().forEach(undo => undo()); vi.useRealTimers(); });
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("sends a code held in view once, and again only after it left the picture (screens-06 F3)", async () => {
  const onScan = vi.fn();
  inView = "WRONG-1";
  render(<QrScanner onScan={onScan} onClose={vi.fn()} feedback={<p role="alert">Not on this request.</p>} />);
  await wait(6000);
  expect(onScan).toHaveBeenCalledExactlyOnceWith("WRONG-1");
  expect(screen.getByRole("dialog", { name: "QR scanner" })).toContainElement(screen.getByRole("alert"));
  inView = "GOOD-2";
  await wait(500);
  expect(onScan).toHaveBeenLastCalledWith("GOOD-2");
  inView = "";
  await wait(2000);
  inView = "WRONG-1";
  await wait(500);
  expect(onScan.mock.calls.map(([code]) => code)).toEqual(["WRONG-1", "GOOD-2", "WRONG-1"]);
});

it("reads a held code as soon as the screen is free, but only once (screens-06-r2 F3)", async () => {
  let busy = true;
  const taken: string[] = [];
  const onScan = vi.fn((code: string) => { if (busy) return false; taken.push(code); });
  inView = "BOX-1";
  render(<QrScanner onScan={onScan} onClose={vi.fn()} feedback={null} />);
  await wait(3000);
  expect(onScan).toHaveBeenCalledWith("BOX-1");
  expect(taken).toEqual([]);
  busy = false;
  await wait(5000);
  expect(taken).toEqual(["BOX-1"]);
});
