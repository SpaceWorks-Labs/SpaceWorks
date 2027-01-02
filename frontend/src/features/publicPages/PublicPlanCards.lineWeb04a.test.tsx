/** line-web-04a P3-F6: plan cadence is translatable, pluralised, and a date-only end keeps its day. */
process.env.TZ = "America/Los_Angeles";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import type * as Api from "../../generated/api";
import { PublicPlanCards } from "./PublicPlanCards";

vi.mock("../../lib/charges", () => ({ useChargesOn: () => true }));

const plan = (overrides: Partial<Api.PublicPlanCard>) => ({ id: 1, name: "Plan", amount: "10.00", currency: "USD", description: "",
  joining_fee: "0", join_mode: "closed", plan_type: "recurring", interval: "monthly", custom_days: null, fixed_end_date: null, ...overrides }) as Api.PublicPlanCard;

it("shows a fixed end date on its own calendar day west of UTC", () => {
  render(<MemoryRouter><PublicPlanCards rows={[plan({ plan_type: "fixed_end", fixed_end_date: "2027-03-31" } as Partial<Api.PublicPlanCard>)]} /></MemoryRouter>);
  const cadence = screen.getByText(/^until /);
  expect(cadence.textContent).toMatch(/31/);
  expect(cadence.textContent).not.toMatch(/30/);
});

it("words a one-day interval in the singular", () => {
  render(<MemoryRouter><PublicPlanCards rows={[plan({ interval: "custom_days", custom_days: 1 } as Partial<Api.PublicPlanCard>)]} /></MemoryRouter>);
  expect(screen.getByText("every day")).toBeInTheDocument();
  expect(screen.queryByText(/every 1 days/)).toBeNull();
});
