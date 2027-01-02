/// <reference types="node" />
import { readFileSync } from "node:fs";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NotFoundPage } from "../../features/NotFoundPage";
import { DelightProvider } from "./DelightProvider";
import { NotFoundWoku, WOKU } from "./NotFoundWoku";

function motion(reduced: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: reduced && query.includes("reduce"), media: query,
    addEventListener() {}, removeEventListener() {} }));
}
const pet = (container: HTMLElement) => container.querySelector<HTMLElement>("[data-woku='pet']")!;
const body = (container: HTMLElement) => container.querySelector<HTMLElement>(".sw-woku-pet-body")!;
const sprite = (container: HTMLElement) => container.querySelector<HTMLElement>(".sw-woku-pet-sprite")!;
const offset = (container: HTMLElement) => Number(body(container).style.transform.match(/translateX\((.+)px\)/)![1]);
const frames = (ms: number) => act(() => { for (let t = 0; t < ms; t += 16) vi.advanceTimersByTime(16); });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "setTimeout", "clearTimeout", "Date", "performance"] });
  Object.defineProperty(window, "innerWidth", { configurable: true, value: 1000 });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); document.documentElement.classList.remove("dark"); });

describe("NotFoundWoku", () => {
  it("is decorative: hidden from assistive tech and inside a no-pointer strip", () => {
    motion(false);
    const { container } = render(<NotFoundWoku />);
    expect(pet(container)).toHaveAttribute("aria-hidden", "true");
    expect(pet(container)).toHaveClass("sw-woku-pet");
    const still = container.querySelector("img")!;
    expect(still).toHaveAttribute("alt", "");
    expect(still).toHaveAttribute("src", "/brand/woku/lost-page.webp");
    expect(still).toHaveAttribute("width", "96");
    expect(sprite(container)).toBeNull(); // he shrugs until he first moves
    expect(container.querySelectorAll("[data-woku]")).toHaveLength(1);
  });

  it("switches to the approved left sheet when heading left, and back", () => {
    motion(false);
    const { container } = render(<NotFoundWoku />);
    frames(32);
    expect(body(container)).toHaveAttribute("data-facing", "right");
    fireEvent.pointerMove(window, { clientX: 900 });
    expect(sprite(container).style.backgroundImage).toContain(WOKU.walkRight.light);
    expect(container.querySelector("img")).toBeNull(); // one Woku: the still gives way to the walk
    fireEvent.pointerMove(window, { clientX: 5 });
    expect(body(container)).toHaveAttribute("data-facing", "left");
    expect(sprite(container).style.backgroundImage).toContain(WOKU.walkLeft.light);
    frames(400);
    const before = offset(container);
    expect(before).toBeLessThan(150); // walked left from 15% of the width
    fireEvent.pointerDown(window, { clientX: 900 });
    expect(body(container)).toHaveAttribute("data-facing", "right");
    expect(sprite(container).style.backgroundImage).toContain(WOKU.walkRight.light);
    frames(400);
    expect(offset(container)).toBeGreaterThan(before);
  });

  it("leaves a few boot prints and naps on frame 6 with a z when left alone", () => {
    motion(false);
    vi.spyOn(Math, "random").mockReturnValue(0.99);
    const { container } = render(<NotFoundWoku />);
    frames(16);
    fireEvent.pointerMove(window, { clientX: 950 });
    frames(5000);
    const prints = container.querySelectorAll(".sw-woku-print");
    expect(prints.length).toBeGreaterThan(0);
    expect(prints.length).toBeLessThanOrEqual(6);
    frames(16000);
    expect(body(container)).toHaveAttribute("data-napping");
    expect(screen.getByText("z")).toBeInTheDocument();
    expect(body(container).style.getPropertyValue("--sw-woku-frame")).toBe("-640px");
    fireEvent.pointerMove(window, { clientX: 100 });
    frames(32);
    expect(body(container)).not.toHaveAttribute("data-napping");
  });

  it("moves on its own once only, for a couple of seconds, and the z stops too", () => {
    motion(false);
    vi.spyOn(Math, "random").mockReturnValue(0.99);
    const { container } = render(<NotFoundWoku />);
    frames(8000); // the 4 s wait, then the 2 s stroll
    const rested = offset(container);
    expect(rested).toBeGreaterThan(150);
    frames(6000);
    expect(offset(container)).toBe(rested);
    expect(readFileSync("src/components/delight/woku.css", "utf8")).not.toMatch(/sw-woku-z 2400ms ease-in-out infinite/);
  });

  it("walks on the dark sticker sheets in dark mode, both ways", () => {
    motion(false);
    document.documentElement.classList.add("dark");
    const { container } = render(<NotFoundWoku />);
    frames(32);
    expect(container.querySelector("img")).toHaveAttribute("src", "/brand/woku/lost-page-dark.webp");
    fireEvent.pointerMove(window, { clientX: 900 });
    expect(sprite(container).style.backgroundImage).toContain(WOKU.walkRight.dark);
    fireEvent.pointerMove(window, { clientX: 5 });
    expect(sprite(container).style.backgroundImage).toContain(WOKU.walkLeft.dark);
    expect(container.querySelector(".sw-woku-plate")).toBeNull();
  });

  it("stays still under reduced motion", () => {
    motion(true);
    const { container } = render(<NotFoundWoku />);
    frames(500);
    fireEvent.pointerMove(window, { clientX: 5 });
    frames(20000);
    expect(body(container)).toHaveAttribute("data-facing", "right");
    expect(body(container).style.transform).toBe("translateX(-50%)");
    expect(body(container)).not.toHaveAttribute("data-napping");
    expect(container.querySelectorAll(".sw-woku-print")).toHaveLength(0);
    expect(sprite(container)).toBeNull();
    expect(container.querySelector("img")).toHaveAttribute("src", "/brand/woku/lost-page.webp");
  });
});

describe("NotFoundPage", () => {
  const page = (path: string, enabled: boolean) => render(<MemoryRouter initialEntries={[path]}>
    <DelightProvider enabled={enabled} artwork={{ tag: { light: "/tag.svg", dark: "/tag.svg" } }}><NotFoundPage /></DelightProvider></MemoryRouter>);

  it("replaces the tag art and the companion with Woku when delight is on", () => {
    motion(false);
    const { container } = page("/m/forge/nowhere", true);
    expect(container.querySelector("[data-woku='pet']")).not.toBeNull();
    expect(container.querySelector('img[src="/tag.svg"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /workshop companion/i })).toBeNull();
    expect(screen.getByRole("heading", { name: "We couldn't find that page" })).toBeInTheDocument();
  });

  it("stays plain with delight off and on kiosk or payment paths", () => {
    motion(false);
    const { container, unmount } = page("/nowhere", false);
    expect(container.querySelector("[data-woku='pet']")).toBeNull();
    unmount();
    for (const path of ["/kiosk/abc/nowhere", "/m/forge/payments/x"]) {
      const view = page(path, true);
      expect(view.container.querySelector("[data-woku='pet']")).toBeNull();
      view.unmount();
    }
  });
});
