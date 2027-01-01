import { render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DelightProvider } from "./DelightProvider";
import { WokuPose } from "./WokuPose";
import { WOKU_POSES, type WokuPoseName } from "./wokuArt";

// Every route class Woku must never reach: kiosk stations, the paired TV and stats TV, check-in and
// scanner stations, checkout and payment, and the staff console (decision 2086).
const NO_WOKU_ROUTES = ["/m/forge/kiosk/0b7c4d1e-1111-4222-8333-944455556666", "/kiosk/0b7c4d1e-1111-4222-8333-944455556666",
  "/display", "/m/forge/display", "/stats/tv", "/m/forge/stats/tv", "/scanner", "/event-check-in/abc", "/m/forge/event-check-in/abc",
  "/m/forge/checkout", "/pay/abc", "/m/forge/member/payments", "/admin/requests", "/m/forge/admin", "/guest-admin",
  "/superadmin", "/now", "/m/forge/now"];

const at = (path: string) => window.history.pushState({}, "", path);
const pose = (container: HTMLElement) => container.querySelector<HTMLElement>("[data-woku='welcome']");
afterEach(() => { at("/"); document.documentElement.classList.remove("dark"); delete window.__TENANT__; });

describe("WokuPose", () => {
  it("is decorative, sized from the file and loaded lazily for the current theme", () => {
    at("/m/forge");
    const { container, unmount } = render(<DelightProvider enabled><WokuPose pose="welcome" /></DelightProvider>);
    const block = pose(container)!;
    expect(block).toHaveAttribute("aria-hidden", "true");
    const img = block.querySelector("img")!;
    expect(img).toHaveAttribute("alt", "");
    expect(img).toHaveAttribute("src", "/brand/woku/welcome.webp");
    expect(img).toHaveAttribute("width", "136");
    expect(img).toHaveAttribute("height", "136");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(block.style.padding).toBe("34px"); // clear space: a quarter of its height
    unmount();
    document.documentElement.classList.add("dark");
    expect(pose(render(<DelightProvider enabled><WokuPose pose="welcome" /></DelightProvider>).container)!.querySelector("img"))
      .toHaveAttribute("src", "/brand/woku/welcome-dark.webp");
  });

  it("shows the pose asked for, light or dark, one file only", () => {
    at("/m/forge");
    for (const name of Object.keys(WOKU_POSES) as WokuPoseName[]) {
      for (const dark of [false, true]) {
        document.documentElement.classList.toggle("dark", dark);
        const view = render(<DelightProvider enabled><WokuPose pose={name} /></DelightProvider>);
        const images = view.container.querySelectorAll(`[data-woku='${name}'] img`);
        expect(images).toHaveLength(1);
        expect(images[0].getAttribute("src")).toBe(`/brand/woku/${name}${dark ? "-dark" : ""}.webp`);
        view.unmount();
      }
    }
  });

  it("never draws past the file's own size", () => {
    at("/m/forge");
    const img = pose(render(<DelightProvider enabled><WokuPose pose="welcome" size={900} /></DelightProvider>).container)!.querySelector("img")!;
    expect(img).toHaveAttribute("width", "512");
  });

  it("follows the deployment and space delight switches", () => {
    at("/m/forge");
    expect(pose(render(<DelightProvider enabled={false}><WokuPose pose="welcome" /></DelightProvider>).container)).toBeNull();
    window.__TENANT__ = { uiDelightEnabled: true };
    expect(pose(render(<DelightProvider spaceFeatures={[]}><WokuPose pose="welcome" /></DelightProvider>).container)).toBeNull();
    expect(pose(render(<DelightProvider spaceFeatures={["ui.delight"]}><WokuPose pose="welcome" /></DelightProvider>).container)).not.toBeNull();
    window.__TENANT__ = { uiDelightEnabled: false };
    expect(pose(render(<DelightProvider spaceFeatures={["ui.delight"]}><WokuPose pose="welcome" /></DelightProvider>).container)).toBeNull();
  });

  it("never shows on kiosk, TV, station, checkout, payment or staff routes", () => {
    for (const path of NO_WOKU_ROUTES) {
      at(path);
      expect(pose(render(<DelightProvider enabled><WokuPose pose="welcome" /></DelightProvider>).container), path).toBeNull();
    }
  });
});
