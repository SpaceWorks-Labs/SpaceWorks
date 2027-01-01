import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DelightProvider } from "../../components/delight/DelightProvider";
import { StaffPanelErrorBoundary } from "./StaffPanelErrorBoundary";

function Boom({ explode }: { explode: boolean }) {
  if (explode) throw new Error("secret stack detail");
  return <p>fine page</p>;
}

describe("route-level error boundary (member, public and kiosk trees)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows a friendly reload card, never the error text, and recovers when the route changes", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { rerender } = render(<StaffPanelErrorBoundary resetKey="/member"><Boom explode /></StaffPanelErrorBoundary>);
    expect(screen.getByText("This page couldn't load")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload page" })).toBeInTheDocument();
    expect(screen.queryByText(/secret stack detail/)).not.toBeInTheDocument();
    rerender(<StaffPanelErrorBoundary resetKey="/m/forge"><Boom explode={false} /></StaffPanelErrorBoundary>);
    expect(screen.getByText("fine page")).toBeInTheDocument();
  });

  it("offers a way home only where no console navigation surrounds it", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { unmount } = render(<StaffPanelErrorBoundary resetKey="/member" escapeHref="/"><Boom explode /></StaffPanelErrorBoundary>);
    expect(screen.getByRole("link", { name: "Go to the home page" })).toHaveAttribute("href", "/");
    unmount();
    render(<StaffPanelErrorBoundary resetKey="tab"><Boom explode /></StaffPanelErrorBoundary>);
    expect(screen.queryByRole("link", { name: "Go to the home page" })).not.toBeInTheDocument();
  });

  it("shows Woku after the actions on the whole-page card only, never on kiosk, TV or staff screens", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const crash = (path: string, escapeHref?: string) => {
      window.history.pushState({}, "", path);
      return render(<DelightProvider enabled><StaffPanelErrorBoundary resetKey={path} escapeHref={escapeHref}><Boom explode /></StaffPanelErrorBoundary></DelightProvider>);
    };
    const page = crash("/m/forge/x", "/");
    const woku = page.container.querySelector("[data-woku]")!;
    expect(woku).toHaveAttribute("aria-hidden", "true");
    expect(woku).toHaveAttribute("data-woku", "something-broke");
    // After the way home, never next to the box logo at the top.
    expect(screen.getByRole("link", { name: "Go to the home page" }).compareDocumentPosition(woku) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    page.unmount();
    for (const path of ["/m/forge/kiosk/0b7c4d1e-1111-4222-8333-944455556666", "/display", "/m/forge/stats/tv", "/scanner", "/m/forge/admin"]) {
      const { container, unmount } = crash(path, "/");
      expect(container.querySelector("[data-woku]"), path).toBeNull();
      unmount();
    }
    expect(crash("/m/forge/x").container.querySelector("[data-woku]")).toBeNull(); // a staff tab: no escapeHref
    window.history.pushState({}, "", "/");
  });

  it("draws the brand logo only on the whole-page card, never inside a staff tab or the kiosk", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const logo = { name: "Space Works — Open makerspace listing" };
    const tab = render(<StaffPanelErrorBoundary resetKey="tab"><Boom explode /></StaffPanelErrorBoundary>);
    expect(screen.getByText("This page couldn't load")).toBeInTheDocument();
    expect(screen.queryByRole("link", logo)).not.toBeInTheDocument();
    expect(screen.queryByRole("main")).not.toBeInTheDocument();
    tab.unmount();
    window.history.pushState({}, "", "/m/forge/x");
    const { container } = render(<DelightProvider enabled><StaffPanelErrorBoundary resetKey="/m/forge/x" escapeHref="/"><Boom explode /></StaffPanelErrorBoundary></DelightProvider>);
    expect(screen.getAllByRole("link", logo)).toHaveLength(1);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    const woku = container.querySelector("[data-woku]")!;
    expect(screen.getByRole("link", { name: "Go to the home page" }).compareDocumentPosition(woku) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    window.history.pushState({}, "", "/");
  });
});
