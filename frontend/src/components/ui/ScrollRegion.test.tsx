import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { expectNoA11yViolations } from "../../test/axe";
import { ScrollRegion } from "./ScrollRegion";

// aud-a11y F6: a keyboard user must be able to focus a box that scrolls a wide table, and hear what it holds.
it("is a named, focusable region around its table", async () => {
  const { container } = render(<ScrollRegion label="Stock history" className="max-h-96">
    <table><caption>Stock history</caption><tbody><tr><td>1</td></tr></tbody></table></ScrollRegion>);
  const region = screen.getByRole("region", { name: "Stock history" });
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region.className).toContain("overflow-x-auto");
  expect(region.className).toContain("max-h-96");
  await expectNoA11yViolations(container);
});
