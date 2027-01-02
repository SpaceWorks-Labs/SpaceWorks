import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouteFallback } from "../../features/public/FamilyHome";
import { DelightProvider } from "./DelightProvider";
import { WokuWalkLoader } from "./WokuWalkLoader";

function motion(reduced: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: reduced && query.includes("reduce"), media: query,
    addEventListener() {}, removeEventListener() {} }));
}
// Every sheet the loader asks for, with its decode() settled by hand.
type Decode = { src: string; resolve: () => void; reject: (error: unknown) => void };
let decodes: Decode[] = [];
class FakeImage {
  src = "";
  decode() { return new Promise<void>((resolve, reject) => { decodes.push({ src: this.src, resolve, reject }); }); }
}
const settle = (how: "resolve" | "reject") => act(async () => {
  decodes.splice(0).forEach(decode => (how === "resolve" ? decode.resolve() : decode.reject(new Error("bad sheet"))));
});
const at = (path: string) => window.history.pushState({}, "", path);
const walk = (container: HTMLElement) => container.querySelector<HTMLElement>("[data-woku='walk']");
const box = (container: HTMLElement) => container.querySelector(".sw-box-loader");
const later = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });
beforeEach(() => { vi.useFakeTimers(); motion(false); decodes = []; vi.stubGlobal("Image", FakeImage); });
afterEach(() => {
  // Unmount under fake timers and let the module-wide hand-off expire, so no test starts on Woku.
  cleanup();
  vi.advanceTimersByTime(1000);
  vi.useRealTimers(); vi.unstubAllGlobals(); at("/"); document.documentElement.classList.remove("dark");
});

describe("WokuWalkLoader", () => {
  it("keeps the box for fast loads, then walks Woku in its place once the sheet has decoded", async () => {
    at("/features");
    const { container } = render(<DelightProvider enabled><RouteFallback /></DelightProvider>);
    later(500);
    expect(box(container)).not.toBeNull();
    expect(walk(container)).toBeNull();
    expect(decodes).toHaveLength(0); // a fast load downloads nothing
    later(700);
    // The sheet is loading: the box stays until it can be drawn, never a blank gap.
    expect(decodes.map(decode => decode.src)).toEqual(["/brand/woku/woku-walk-right.webp"]);
    expect(box(container)).not.toBeNull();
    expect(walk(container)).toBeNull();
    await settle("resolve");
    expect(box(container)).toBeNull();
    const woku = walk(container)!;
    expect(woku).toHaveAttribute("aria-hidden", "true");
    expect(woku).toHaveClass("sw-woku-walk");
    expect(woku.style.backgroundImage).toContain("/brand/woku/woku-walk-right.webp");
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.getByRole("status", { name: "Opening Space Works…" })).toBeInTheDocument();
  });

  it("keeps the box when the sheet cannot be decoded", async () => {
    at("/features");
    const { container } = render(<DelightProvider enabled><RouteFallback /></DelightProvider>);
    later(1000);
    await settle("reject");
    later(4000);
    expect(walk(container)).toBeNull();
    expect(box(container)).not.toBeNull();
    expect(screen.getByRole("status", { name: "Opening Space Works…" })).toBeInTheDocument();
  });

  it("hands Woku to the next loader of a chain at once, and starts on the box again after a pause", async () => {
    at("/features");
    const first = render(<DelightProvider enabled><RouteFallback /></DelightProvider>);
    later(1000);
    await settle("resolve");
    expect(walk(first.container)).not.toBeNull();
    first.unmount();
    const second = render(<DelightProvider enabled><WokuWalkLoader label="Loading site…" /></DelightProvider>);
    expect(walk(second.container)).not.toBeNull();
    expect(box(second.container)).toBeNull();
    second.unmount();
    later(1000);
    const third = render(<DelightProvider enabled><RouteFallback /></DelightProvider>);
    expect(box(third.container)).not.toBeNull();
    expect(walk(third.container)).toBeNull();
  });

  it("shows the thinking still, not the walk, under reduced motion, dark file in the dark theme", async () => {
    at("/m/forge");
    motion(true);
    document.documentElement.classList.add("dark");
    const { container } = render(<DelightProvider enabled><WokuWalkLoader label="Loading site…" /></DelightProvider>);
    later(1200);
    expect(decodes.map(decode => decode.src)).toEqual(["/brand/woku/thinking-dark.webp"]);
    await settle("resolve");
    expect(walk(container)).toBeNull();
    const still = container.querySelector("[data-woku='thinking']")!;
    expect(still.tagName).toBe("IMG");
    expect(still).toHaveAttribute("src", "/brand/woku/thinking-dark.webp");
    expect(still).toHaveAttribute("alt", "");
    expect(still).toHaveAttribute("aria-hidden", "true");
    expect(still).toHaveAttribute("width", "112");
    expect(container.querySelectorAll("[data-woku]")).toHaveLength(1);
  });

  it("stays the box with delight off and on kiosk, TV, station, staff and presence-wall routes", () => {
    at("/features");
    const off = render(<DelightProvider enabled={false}><WokuWalkLoader label="Loading" /></DelightProvider>);
    later(5000);
    expect(walk(off.container)).toBeNull();
    expect(box(off.container)).not.toBeNull();
    off.unmount();
    for (const path of ["/display", "/m/forge/stats/tv", "/m/forge/kiosk/0b7c4d1e-1111-4222-8333-944455556666", "/scanner",
      "/event-check-in/abc", "/m/forge/admin", "/superadmin", "/now", "/m/forge/now"]) {
      at(path);
      const { container, unmount } = render(<DelightProvider enabled><RouteFallback /></DelightProvider>);
      later(5000);
      expect(walk(container), path).toBeNull();
      expect(box(container), path).not.toBeNull();
      unmount();
    }
    expect(decodes).toHaveLength(0); // where Woku may not show, its sheet is never fetched
  });
});
