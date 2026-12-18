import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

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
});
