import { render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DelightProvider } from "./DelightProvider";
import { PatchHero } from "./PatchHero";

// Every route class Patch must never reach: kiosk stations, the paired TV and stats TV, check-in and
// scanner stations, checkout and payment, and the staff console (decision 2086).
const NO_PATCH_ROUTES = ["/m/forge/kiosk/0b7c4d1e-1111-4222-8333-944455556666", "/kiosk/0b7c4d1e-1111-4222-8333-944455556666",
  "/display", "/m/forge/display", "/stats/tv", "/m/forge/stats/tv", "/scanner", "/event-check-in/abc", "/m/forge/event-check-in/abc",
  "/m/forge/checkout", "/pay/abc", "/m/forge/member/payments", "/admin/requests", "/m/forge/admin", "/guest-admin",
  "/superadmin", "/now", "/m/forge/now"];

const at = (path: string) => window.history.pushState({}, "", path);
const hero = (container: HTMLElement) => container.querySelector<HTMLElement>("[data-patch='hero']");
afterEach(() => { at("/"); document.documentElement.classList.remove("dark"); delete window.__TENANT__; });

describe("PatchHero", () => {
  it("is decorative, sized from the file and loaded lazily for the current theme", () => {
    at("/m/forge");
    const { container, unmount } = render(<DelightProvider enabled><PatchHero /></DelightProvider>);
    const block = hero(container)!;
    expect(block).toHaveAttribute("aria-hidden", "true");
    const img = block.querySelector("img")!;
    expect(img).toHaveAttribute("alt", "");
    expect(img).toHaveAttribute("src", "/brand/patch/patch-idle.webp");
    expect(img).toHaveAttribute("width", "136");
    expect(img).toHaveAttribute("height", "136");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(block.style.padding).toBe("34px"); // clear space: a quarter of its height
    unmount();
    document.documentElement.classList.add("dark");
    expect(hero(render(<DelightProvider enabled><PatchHero /></DelightProvider>).container)!.querySelector("img"))
      .toHaveAttribute("src", "/brand/patch/patch-idle-dark.webp");
  });

  it("never draws past the file's own size", () => {
    at("/m/forge");
    const img = hero(render(<DelightProvider enabled><PatchHero size={600} /></DelightProvider>).container)!.querySelector("img")!;
    expect(img).toHaveAttribute("width", "272");
  });

  it("follows the deployment and space delight switches", () => {
    at("/m/forge");
    expect(hero(render(<DelightProvider enabled={false}><PatchHero /></DelightProvider>).container)).toBeNull();
    window.__TENANT__ = { uiDelightEnabled: true };
    expect(hero(render(<DelightProvider spaceFeatures={[]}><PatchHero /></DelightProvider>).container)).toBeNull();
    expect(hero(render(<DelightProvider spaceFeatures={["ui.delight"]}><PatchHero /></DelightProvider>).container)).not.toBeNull();
    window.__TENANT__ = { uiDelightEnabled: false };
    expect(hero(render(<DelightProvider spaceFeatures={["ui.delight"]}><PatchHero /></DelightProvider>).container)).toBeNull();
  });

  it("never shows on kiosk, TV, station, checkout, payment or staff routes", () => {
    for (const path of NO_PATCH_ROUTES) {
      at(path);
      expect(hero(render(<DelightProvider enabled><PatchHero /></DelightProvider>).container), path).toBeNull();
    }
  });
});
