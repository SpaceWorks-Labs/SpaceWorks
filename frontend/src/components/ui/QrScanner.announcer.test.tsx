import { act, render, screen } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { announcerRegion, listenToAnnouncer } from "../../test/announcer";
import { LiveAnnouncer } from "./EmptyState";
import { LiveStatus } from "./LiveStatus";
import { Modal } from "./Modal";
import QrScanner from "./QrScanner";

// aud-a11y-r2 F2: the scan count at the desk is read from a region inside the scanner's own aria-modal layer, not from
// the page or the Modal below it, whose layers are inert while the scanner is open.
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

function Handover() {
  const [scanned, setScanned] = useState<string[]>([]);
  return <QrScanner onClose={() => undefined} onScan={code => setScanned(list => [...list, code])}
    feedback={scanned.length ? <LiveStatus>{`${scanned.length} tools scanned`}</LiveStatus> : null} />;
}

it("reads the scan count from the scanner's own layer, once per change", async () => {
  render(<StrictMode><LiveAnnouncer><Modal open title="Hand over" onClose={() => undefined}><Handover /></Modal></LiveAnnouncer></StrictMode>);
  const scanner = screen.getByRole("dialog", { name: "QR scanner" });
  const regions = Array.from(document.querySelectorAll<HTMLElement>("[data-live-announcer]"));
  const inside = listenToAnnouncer(announcerRegion(scanner));
  const outside = regions.filter(region => !scanner.contains(region)).map(region => listenToAnnouncer(region));
  expect(outside).toHaveLength(2); // the page's and the Modal's
  inView = "T-1";
  await wait(1000);
  inView = "";
  await wait(2000);
  inView = "T-2";
  await wait(1000);
  await wait(100); // the effects of the last scan flush when act() ends; let their frame run
  expect(inside.said).toEqual(["1 tools scanned", "2 tools scanned"]);
  expect(inside.holds()).toEqual(["2 tools scanned"]);
  expect(outside.flatMap(log => log.said)).toEqual([]);
});
