// persona-fx-public F7: an event at the space shows the space's accessibility notes; an outside venue does not borrow them.
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { EventVenueDetails } from "./EventVenueDetails";

it("shows the space's notes for an event held at the space, naming the building (r2 F5)", () => {
  render(<EventVenueDetails venue={{ location: "Lab", delivery_mode: "in_person" }} accessibilityNotes="Step-free side door." spaceName="Forge Lab" />);
  expect(screen.getByRole("heading", { name: "Accessibility at Forge Lab" })).toBeInTheDocument();
  expect(screen.getByText("Step-free side door.")).toBeInTheDocument();
});

it("does not attach the space's notes to an outside venue", () => {
  render(<EventVenueDetails venue={{ location: "Town hall", venue_address: "1 High St" }} accessibilityNotes="Step-free side door." />);
  expect(screen.getByText("1 High St")).toBeInTheDocument();
  expect(screen.queryByText("Step-free side door.")).toBeNull();
});

it("gives an online-only event no accessibility block (r2 F5)", () => {
  const { container } = render(<EventVenueDetails venue={{ location: "", delivery_mode: "online" }} accessibilityNotes="Step-free side door." spaceName="Forge Lab" />);
  expect(screen.queryByText("Step-free side door.")).toBeNull();
  expect(container).toBeEmptyDOMElement();
});
