// persona-fx-public F7: an event at the space shows the space's accessibility notes; an outside venue does not borrow them.
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { EventVenueDetails } from "./EventVenueDetails";

it("shows the space's notes for an event held at the space", () => {
  render(<EventVenueDetails venue={{ location: "Lab" }} accessibilityNotes="Step-free side door." />);
  expect(screen.getByRole("heading", { name: "Accessibility" })).toBeInTheDocument();
  expect(screen.getByText("Step-free side door.")).toBeInTheDocument();
});

it("does not attach the space's notes to an outside venue", () => {
  render(<EventVenueDetails venue={{ location: "Town hall", venue_address: "1 High St" }} accessibilityNotes="Step-free side door." />);
  expect(screen.getByText("1 High St")).toBeInTheDocument();
  expect(screen.queryByText("Step-free side door.")).toBeNull();
});
