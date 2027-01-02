import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { PolicyFields } from "./PolicyFields";
import type { PolicySettings } from "./types";

const settings = (patch: Partial<PolicySettings>) => ({ enabled: true, request_phase: "both", request_opens_at: null, request_closes_at: null, claim_due_at: "2026-12-01T00:00:00Z",
  award_mode: "fixed_tier", tier_rules: { tier_1: { amount_minor: 10000 }, tier_2: { amount_minor: 20000 } }, allowed_categories: [], category_limits: {}, min_distance_km: null,
  award_accept_days: 7, eligible_countries: [], eligible_cohorts: [], exclusions: [], permitted_venue_sources: [], attendance_required: false, required_submission: null, ...patch }) as unknown as PolicySettings;
let latest: PolicySettings;
function Editor({ start }: { start: PolicySettings }) { const [value, setValue] = useState(start); latest = value; return <PolicyFields value={value} currency="INR" onChange={setValue} />; }

it("adds a tier without replacing another one (F20)", () => {
  render(<Editor start={settings({})} />);
  fireEvent.click(screen.getAllByRole("button", { name: "Remove tier" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Add tier" }));
  expect(latest.tier_rules).toEqual({ tier_2: { amount_minor: 20000 }, tier_1: { amount_minor: 1 } });
});

it("refuses a repeated tier key instead of deleting a tier (F20)", () => {
  render(<Editor start={settings({})} />);
  fireEvent.change(screen.getByLabelText("Tier 1 key"), { target: { value: "tier_2" } });
  expect(Object.keys(latest.tier_rules)).toEqual(["tier_1", "tier_2"]);
  expect(screen.getAllByText("Another tier already uses this key.")).toHaveLength(2);
  expect((screen.getByLabelText("Tier 1 key") as HTMLInputElement).validity.customError).toBe(true);
});

it("takes a percentage, not basis points (F21)", () => {
  render(<Editor start={settings({ award_mode: "percentage", tier_rules: { basis_points: 10000, cap_minor: 100 } as never })} />);
  expect(screen.getByLabelText("Percentage of the estimate")).toHaveValue(100);
  fireEvent.change(screen.getByLabelText("Percentage of the estimate"), { target: { value: "12.5" } });
  expect(latest.tier_rules).toMatchObject({ basis_points: 1250 });
});
