import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PublicActionCard } from "./PublicActionCard";

it("reserves the measured mobile bar height as it wraps and clears it on unmount", () => {
  let resize: ResizeObserverCallback | undefined;
  const observe = vi.fn();
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: ResizeObserverCallback) { resize = callback; }
    observe = observe;
    disconnect = disconnect;
  });
  vi.stubGlobal("matchMedia", vi.fn(() => ({
    matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })));
  let height = 154;
  const rect = HTMLElement.prototype.getBoundingClientRect;
  const geometry = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const bounds = rect.call(this);
    return this.classList.contains("sw-public-mobile-bar") ? { ...bounds, height } : bounds;
  });
  const reserve = () => document.documentElement.style.getPropertyValue("--public-mobile-action-height");
  const title = "A long event title that spans several lines in the mobile action bar";
  const view = render(<PublicActionCard title={title} state="open" mobileBar={{ summary: title, label: "Register" }} />);
  try {
    expect(screen.getByText(title)).toBeVisible();
    expect(observe).toHaveBeenCalledWith(screen.getByRole("button", { name: "Register" }).closest(".sw-public-mobile-bar"), { box: "border-box" });
    expect(reserve()).toBe("154px");
    height = 202;
    act(() => resize?.([], {} as ResizeObserver));
    expect(reserve()).toBe("202px");
    view.unmount();
    expect(disconnect).toHaveBeenCalledOnce();
    expect(reserve()).toBe("");
  } finally {
    view.unmount();
    geometry.mockRestore();
    vi.unstubAllGlobals();
  }
});
