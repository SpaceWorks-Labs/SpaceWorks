import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DateChip } from "./DateChip";
import { expectNoA11yViolations } from "../../test/axe";

it("DateChip renders its contract and remains accessible", async () => {
  
  const { container } = render(<DateChip date="2026-10-14" />);
  expect(screen.getByText("Oct")).toBeVisible();
  expect(screen.getByText("14")).toBeVisible();
  await expectNoA11yViolations(container);
});

it("uses the regional date order for its accessible label", () => {
  const languages = vi.spyOn(navigator, "languages", "get").mockReturnValue(["en-GB"]);
  try {
    render(<DateChip date="2026-10-14" />);
    expect(screen.getByLabelText("14 October 2026")).toHaveAttribute("datetime", "2026-10-14");
  } finally {
    languages.mockRestore();
  }
});

it("renders an instant on the requested local day", () => {
  render(<DateChip date="2026-12-01T00:30:00Z" timeZone="America/Los_Angeles" />);
  expect(screen.getByText("Nov")).toBeVisible();
  expect(screen.getByText("30")).toBeVisible();
});

it("keeps calendar dates stable, mutes drafts, and handles an invalid date", () => {
  const { rerender } = render(<DateChip date="2026-10-14" draft />);
  expect(screen.getByText("14")).toBeVisible();
  expect(screen.getByText("Oct")).toHaveClass("bg-surface");
  rerender(<DateChip date="invalid" />);
  expect(screen.getByText("Unknown date")).toBeVisible();
});
