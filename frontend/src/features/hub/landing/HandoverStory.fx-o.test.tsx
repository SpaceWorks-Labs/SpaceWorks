import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { HandoverStory } from "./HandoverStory";

it("announces a manual step only and keeps the scroll-driven list quiet", () => {
  const view = render(<HandoverStory reached={1} />);
  expect(screen.getByRole("list")).not.toHaveAttribute("aria-live");
  view.rerender(<HandoverStory reached={2} />);
  expect(screen.getByText("Ready for pickup")).toBeVisible();
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
  fireEvent.click(screen.getByRole("button", { name: "Next step: Issued" }));
  expect(screen.getByRole("status")).toHaveTextContent(/^Issued · On loan$/);
  view.rerender(<HandoverStory reached={4} />);
  expect(screen.getByText("Returned", { selector: "span" })).toBeVisible();
  expect(screen.getByRole("status")).toHaveTextContent(/^Issued · On loan$/);
});
