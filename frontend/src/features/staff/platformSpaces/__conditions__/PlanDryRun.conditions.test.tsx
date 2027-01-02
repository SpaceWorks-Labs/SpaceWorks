import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { PlanForm } from "../PlanForm";
import { lowersPlan, type HostingPlan, type PlanBody } from "../plansApi";

// Decision 1132(c): a plan edit that lowers limits or removes a feature is dry-run first (PATCH ?dry_run=true).
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const plan: HostingPlan = { id: 5, key: "basic", name: "Basic", description: "", is_active: true, trial_days: 0, price_minor: 0, currency: "USD",
  billing_period: "monthly", limits: { members: 100 }, allowed_modules: [], space_count: 3, created_at: "", updated_at: "" };
const over = [{ makerspace_id: 8, name: "North Lab", resources: [{ key: "members", label: "Members", used: 40, limit: 10 }], disallowed_modules: [] }];
const show = (done = vi.fn()) => { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><PlanForm plan={plan} onDone={done} /></QueryClientProvider>); return done; };
const members = () => screen.getByLabelText("Members", { selector: "input[type=number]" });
const calls = () => staffRequest.mock.calls.filter(call => call[1]?.method === "PATCH").map(call => String(call[0]));
beforeEach(() => { staffRequest.mockReset(); });

describe("plan edit dry run", () => {
  it("lowering a limit sends the dry run first and shows who would be over, saving nothing yet", async () => {
    staffRequest.mockResolvedValue({ ...plan, over_limit: over, dry_run: true });
    show();
    fireEvent.change(members(), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    const summary = await screen.findByRole("region", { name: "Spaces over the new plan" });
    expect(within(summary).getByText("North Lab")).toBeVisible();
    expect(within(summary).getByText(/Nothing is saved yet/)).toBeVisible();
    expect(calls()).toEqual(["/admin/platform/hosting-plans/5?dry_run=true"]);
  });
  it("confirming then sends the real save, and the post-save list is the fallback", async () => {
    staffRequest.mockImplementation((path: string) => Promise.resolve({ ...plan, over_limit: over, dry_run: path.includes("dry_run") }));
    const done = show();
    fireEvent.change(members(), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save the plan anyway" }));
    await waitFor(() => expect(calls()).toEqual(["/admin/platform/hosting-plans/5?dry_run=true", "/admin/platform/hosting-plans/5"]));
    expect(await screen.findByText("Plan saved. Some spaces are now over it.")).toBeVisible();
    expect(done).not.toHaveBeenCalled();
  });
  it("Back to editing keeps the typed value and never sends the real save", async () => {
    staffRequest.mockResolvedValue({ ...plan, over_limit: over, dry_run: true });
    show();
    fireEvent.change(members(), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    fireEvent.click(await screen.findByRole("button", { name: "Back to editing" }));
    expect(members()).toHaveValue(10);
    expect(calls()).toHaveLength(1);
  });
  it("a dry run with nobody over saves straight away", async () => {
    staffRequest.mockImplementation((path: string) => Promise.resolve({ ...plan, over_limit: [], dry_run: path.includes("dry_run") }));
    const done = show();
    fireEvent.change(members(), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    expect(calls()).toHaveLength(2);
  });
  it("an edit that lowers nothing skips the dry run", async () => {
    staffRequest.mockResolvedValue({ ...plan, over_limit: [] });
    const done = show();
    fireEvent.change(members(), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    expect(calls()).toEqual(["/admin/platform/hosting-plans/5"]);
  });
  it("a refused dry run shows the sentence in the form and sends no save", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "That plan name is taken.", code: "invalid" }));
    show();
    fireEvent.change(members(), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/taken|didn't work/i);
    expect(calls()).toHaveLength(1);
  });
  it("sends the dry run once while it is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.change(members(), { target: { value: "10" } });
    const form = screen.getByRole("button", { name: "Save plan" }).closest("form")!;
    fireEvent.submit(form);
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    fireEvent.submit(form);
    expect(calls()).toHaveLength(1);
    finish({ ...plan, over_limit: [], dry_run: true });
  });
  it("lowersPlan: a number below the old one, unlimited to a number, or fewer features lower; the reverse does not", () => {
    const body = (limits: PlanBody["limits"], allowed_modules: string[] = []) => ({ ...plan, limits, allowed_modules }) as PlanBody;
    expect(lowersPlan(plan, body({ members: 10 }))).toBe(true);
    expect(lowersPlan({ ...plan, limits: {} }, body({ members: 10 }))).toBe(true);
    expect(lowersPlan(plan, body({ members: null }))).toBe(false);
    expect(lowersPlan(plan, body({ members: 200 }))).toBe(false);
    expect(lowersPlan(plan, body({ members: 100 }, ["events"]))).toBe(true);
    expect(lowersPlan({ ...plan, allowed_modules: ["events"] }, body({ members: 100 }, ["events", "shop"]))).toBe(false);
  });
});

it("keeps the exact bytes of a limit nobody edited, and puts the keyboard in the form (screens-04 F30)", async () => {
  staffRequest.mockReset(); staffRequest.mockResolvedValue({ ...plan, over_limit: [] });
  const exact = { ...plan, limits: { members: 100, storage: 1_600_001 } } as HostingPlan;
  render(<QueryClientProvider client={new QueryClient()}><PlanForm plan={exact} onDone={vi.fn()} /></QueryClientProvider>);
  expect(screen.getByLabelText("Name")).toHaveFocus();
  expect(screen.getByLabelText(/Storage \(MB\)/)).toHaveValue(1.526);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Basic plus" } });
  fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  expect(JSON.parse(String(staffRequest.mock.calls[0][1].body)).limits.storage).toBe(1_600_001);
});
