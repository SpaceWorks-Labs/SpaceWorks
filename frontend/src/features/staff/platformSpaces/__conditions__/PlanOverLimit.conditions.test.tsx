import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PlanForm } from "../PlanForm";
import type { HostingPlan } from "../plansApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const plan: HostingPlan = { id: 5, key: "basic", name: "Basic", description: "", is_active: true, trial_days: 0, price_minor: 0, currency: "USD",
  billing_period: "monthly", limits: { members: 100 }, allowed_modules: [], space_count: 3, created_at: "", updated_at: "" };
const wrap = (done = vi.fn()) => { render(<QueryClientProvider client={new QueryClient()}><PlanForm plan={plan} onDone={done} /></QueryClientProvider>); return done; };

describe("hosting plan edit that leaves spaces over it (decision 1132c)", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  it("warns before saving that nothing is deleted, then lists the spaces over the new limit and waits for Done", async () => {
    staffRequest.mockResolvedValue({ ...plan, limits: { members: 10 }, over_limit: [{ makerspace_id: 8, name: "North Lab",
      resources: [{ key: "members", label: "Members", used: 40, limit: 10 }], disallowed_modules: [] }] });
    const done = wrap();
    expect(screen.getByText(/never deletes anything/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    const summary = await screen.findByRole("region", { name: "Spaces over the new plan" });
    expect(within(summary).getByText("North Lab")).toBeInTheDocument();
    expect(within(summary).getByText(/using 40, limit 10/)).toBeInTheDocument();
    expect(done).not.toHaveBeenCalled();
    fireEvent.click(within(summary).getByRole("button", { name: "Done" }));
    expect(done).toHaveBeenCalledTimes(1);
  });
  it("closes straight away when no space is over", async () => {
    staffRequest.mockResolvedValue({ ...plan, over_limit: [] });
    const done = wrap();
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await vi.waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("region", { name: "Spaces over the new plan" })).not.toBeInTheDocument();
  });
});
