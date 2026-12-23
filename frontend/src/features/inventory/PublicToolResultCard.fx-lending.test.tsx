import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ResultCard } from "./PublicToolResultCard";

it("says a self-checkout is on loan and when it is due, in the space's zone (persona-fx-lending F8)", () => {
  render(<ResultCard result={{ public_token: "loan", status: "checked_out", due_at: "2026-12-24T23:30:00Z", time_zone: "Europe/Berlin",
    items: [{ product_name: "Drill", quantity: 1 }] }} />);
  const label = screen.getByText(/^On loan · due /);
  expect(label.textContent).toMatch(/Dec 25, 2026/);
  expect(screen.queryByText(/Unknown status/)).toBeNull();
});
