import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { OverflowMenu } from "./OverflowMenu";

it.each([
  { left: 12, right: 56, expected: 12 },
  { left: 182, right: 226, expected: 0 },
  { left: 319, right: 363, expected: 107 },
])("keeps the menu inside a 375px viewport from a trigger at $left", ({ left, right, expected }) => {
  const viewport = vi.spyOn(document.documentElement, "clientWidth", "get").mockReturnValue(375);
  const width = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(256);
  const { container } = render(<OverflowMenu actions={[{ label: "Archive", onClick: vi.fn() }]} />);
  const button = screen.getByRole("button", { name: "More actions" });
  const rect = { ...button.getBoundingClientRect(), left, right };
  vi.spyOn(button, "getBoundingClientRect").mockReturnValue(rect);
  vi.spyOn(container.firstElementChild!, "getBoundingClientRect").mockReturnValue(rect);
  try {
    fireEvent.click(button);
    expect(screen.getByRole("menu")).toHaveStyle({ left: `${expected - left}px` });
  } finally {
    width.mockRestore();
    viewport.mockRestore();
  }
});
