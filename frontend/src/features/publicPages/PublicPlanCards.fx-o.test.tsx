import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { PublicPlanCards } from "./PublicPlanCards";
import type { PublicPlanCard } from "../../generated/api";

const { tenant } = vi.hoisted(() => ({ tenant: { mode: "central" } }));
vi.mock("../../lib/charges", () => ({ useChargesOn: () => false }));
vi.mock("../../lib/tenant", async actual => ({
  ...await actual<typeof import("../../lib/tenant")>(), useOptionalTenant: () => tenant,
}));

it.each([["single", "/member"], ["central", "/m/lab/member"]])("uses the member route in %s mode", (mode, href) => {
  tenant.mode = mode;
  const plan = { id: 2, name: "Community", join_mode: "open", description: "" } as PublicPlanCard;
  render(<MemoryRouter><PublicPlanCards rows={[plan]} slug="lab" /></MemoryRouter>);
  expect(screen.getByRole("link", { name: "Join" })).toHaveAttribute("href", href);
});
