import { act, render as rtlRender } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DelightProvider } from "./DelightProvider";
import { WokuMoment } from "./WokuMoment";

// Woku is a delight: it follows the delight switch and the shared kiosk/display/staff path guard.
const render = (ui: ReactElement, { enabled = true, path = "/features" } = {}) =>
  rtlRender(<MemoryRouter initialEntries={[path]}><DelightProvider enabled={enabled}>{ui}</DelightProvider></MemoryRouter>);

const original = { io: window.IntersectionObserver, matchMedia: window.matchMedia };
afterEach(() => {
  window.IntersectionObserver = original.io; window.matchMedia = original.matchMedia;
  document.documentElement.classList.remove("dark");
});
function media(reduce: boolean) {
  window.matchMedia = vi.fn((query: string) => ({ matches: query.includes("reduce") ? reduce : false, media: query,
    addEventListener: vi.fn(), removeEventListener: vi.fn() })) as never;
}
function observer() {
  const seen: IntersectionObserverCallback[] = [];
  window.IntersectionObserver = vi.fn(function (this: unknown, cb: IntersectionObserverCallback) {
    seen.push(cb); return { observe: vi.fn(), disconnect: vi.fn(), unobserve: vi.fn() };
  }) as never;
  return seen;
}

describe("WokuMoment", () => {
  it("is decorative and uses the shipped sheet for the theme, never a flip", () => {
    media(false);
    const seen = observer();
    const near = () => act(() => seen.at(-1)!([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver));
    const { container, unmount } = render(<WokuMoment />);
    near();
    const woku = container.querySelector<HTMLElement>("[data-woku='moment']")!;
    expect(woku).toHaveAttribute("aria-hidden", "true");
    expect(woku.style.backgroundImage).toContain("/brand/woku/woku-walk-right.webp");
    expect(woku.style.transform).toBe("");
    unmount();
    document.documentElement.classList.add("dark");
    const left = render(<WokuMoment facing="left" />).container.querySelector<HTMLElement>("[data-woku='moment']")!;
    near();
    expect(left.style.backgroundImage).toContain("/brand/woku/woku-walk-left-dark.webp");
  });

  it("trots once when it scrolls into view", () => {
    media(false);
    const seen = observer();
    const { container } = render(<WokuMoment />);
    const woku = container.querySelector("[data-woku='moment']")!;
    expect(woku).not.toHaveAttribute("data-trot");
    act(() => seen[0]([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver));
    expect(woku).toHaveAttribute("data-trot");
  });

  it("is absent when delight is off or on a display, kiosk or staff route", () => {
    media(false);
    const seen = observer();
    expect(render(<WokuMoment />, { enabled: false }).container.querySelector("[data-woku='moment']")).toBeNull();
    for (const path of ["/m/alpha/display", "/kiosk", "/m/alpha/admin"]) {
      expect(render(<WokuMoment />, { path }).container.querySelector("[data-woku='moment']")).toBeNull();
    }
    expect(seen).toHaveLength(0);
  });

  it("loads its sheet only once it comes near the viewport (it sits below the first screen)", () => {
    media(false);
    const seen = observer();
    const { container } = render(<WokuMoment />);
    const woku = container.querySelector<HTMLElement>("[data-woku='moment']")!;
    expect(woku.style.backgroundImage).toBe("");
    expect(seen).toHaveLength(2); // the trot observer and the near-viewport one
    act(() => seen[1]([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver));
    expect(woku.style.backgroundImage).toContain("/brand/woku/woku-walk-right.webp");
    expect(woku).not.toHaveAttribute("data-trot");
  });

  it("follows the space's ui.delight switch, not only the deployment flag", () => {
    media(false); observer();
    window.__TENANT__ = { uiDelightEnabled: true };
    const space = (features: string[]) => rtlRender(<MemoryRouter initialEntries={["/m/alpha"]}><DelightProvider spaceFeatures={features}><WokuMoment /></DelightProvider></MemoryRouter>);
    expect(space([]).container.querySelector("[data-woku='moment']")).toBeNull();
    expect(space(["ui.delight"]).container.querySelector("[data-woku='moment']")).not.toBeNull();
    delete window.__TENANT__;
  });

  it("stays a still frame under reduced motion", () => {
    media(true);
    const seen = observer();
    const { container } = render(<WokuMoment />);
    expect(seen).toHaveLength(0);
    expect(container.querySelector("[data-woku='moment']")).not.toHaveAttribute("data-trot");
    // No observer to wait for, so the still frame's sheet is set straight away.
    expect(container.querySelector<HTMLElement>("[data-woku='moment']")!.style.backgroundImage).toContain("/brand/woku/");
  });
});
