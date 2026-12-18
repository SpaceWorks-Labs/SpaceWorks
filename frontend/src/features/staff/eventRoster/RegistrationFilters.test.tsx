import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { RegistrationFiltersBar } from "./RegistrationFilters";

it("stacks the filter controls in one shrinkable column on a phone so selects never reach the screen edge", () => {
  render(<RegistrationFiltersBar value={{}} onChange={vi.fn()} tickets={[{ id: 1, name: "A very long ticket type name that would stretch a select" } as never]} />);
  const group = screen.getByRole("group", { name: "Filter registrations" });
  expect(group).toHaveClass("grid-cols-1", "sm:grid-cols-3");
  for (const select of screen.getAllByRole("combobox")) expect(select).toHaveClass("w-full", "min-w-0", "max-w-full");
});

it("offers each status as a counted queue, with cancelled and rejected together (DEEP-UX-2)", () => {
  const onChange = vi.fn();
  render(<RegistrationFiltersBar value={{}} onChange={onChange} tickets={[]}
    counts={{ pending_approval: 2, waitlisted: 1, registered: 5, attended: 3, cancelled: 1, rejected: 1 }} />);
  expect(screen.getByRole("radio", { name: "All (13)" })).toHaveAttribute("aria-checked", "true");
  screen.getByRole("radio", { name: "Cancelled or rejected (2)" }).click();
  expect(onChange).toHaveBeenCalledWith({ status: "cancelled,rejected" });
});
