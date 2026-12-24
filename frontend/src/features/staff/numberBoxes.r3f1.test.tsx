/** line-web-04b r3 F1 (decision 2273): a number box kept as text is refused when emptied, never saved as 0. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BillingSettingsSection } from "./platformSpaces/BillingSettingsSection";
import { PlanForm } from "./platformSpaces/PlanForm";
import type { HostingPlan } from "./platformSpaces/plansApi";
import { BatchCompleteDialog } from "./panels/machine/BatchDialogs";
import type { StaffJob } from "./panels/machine/machineJobsApi";
import { ServiceStateDialog } from "./repairs/ServiceStateDialog";
import type { IssueDetail } from "./repairs/repairsApi";
import { TiersEditor } from "./sponsors/TiersEditor";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET");
const sent = () => JSON.parse(String(writes()[0][1].body));
const plan: HostingPlan = { id: 5, key: "basic", name: "Basic", description: "", is_active: true, trial_days: 14, price_minor: 900, currency: "USD",
  billing_period: "monthly", limits: {}, allowed_modules: [], space_count: 0, created_at: "", updated_at: "" };
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ ...plan, over_limit: [] }); });

describe("hosting plan", () => {
  it("an emptied price or trial sends nothing and the field says why", () => {
    wrap(<PlanForm plan={plan} onDone={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "" } });
    expect(screen.getByText("Enter a price. Use 0 for a free plan.")).toBeVisible();
    expect(screen.getByLabelText("Price")).toHaveAccessibleDescription(/Enter a price/);
    fireEvent.submit(screen.getByRole("form", { name: "Edit Basic" }));
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Trial days"), { target: { value: "" } });
    expect(screen.getByText("Enter the trial days. Use 0 for no trial.")).toBeVisible();
    fireEvent.submit(screen.getByRole("form", { name: "Edit Basic" }));
    expect(writes()).toEqual([]);
  });
  it("a typed 0 is sent as a free plan with no trial", async () => {
    wrap(<PlanForm plan={plan} onDone={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("Trial days"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(sent()).toMatchObject({ price_minor: 0, trial_days: 0 });
  });
});

describe("billing grace days", () => {
  const stored = { auto_enforce_enabled: true, grace_days: 7, online_billing_switch: false, provider: "", razorpay_key_id: "", notice_templates: {}, updated_at: "" };
  it("an emptied box sends nothing and says why; a typed 0 is sent", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? { ...stored, ...JSON.parse(String(init.body)) } : stored);
    wrap(<BillingSettingsSection />);
    const box = await screen.findByLabelText("Grace days after the due date");
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.getByText("Enter the grace days. Use 0 for none.")).toBeVisible();
    fireEvent.submit(screen.getByRole("form", { name: "Billing settings" }));
    expect(writes()).toEqual([]);
    fireEvent.change(box, { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save billing settings" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(sent()).toMatchObject({ grace_days: 0 });
  });
});

describe("boxes the browser refuses when empty", () => {
  const job = (id: number) => ({ id, title: `Job ${id}`, estimated_minutes: 30 }) as unknown as StaffJob;
  it("batch total minutes: emptied sends nothing, a typed 0 is sent", async () => {
    wrap(<BatchCompleteDialog batchId={3} jobs={[job(1), job(2)]} makerspaceId={7} typeId={2} unitLabel="g" hasPool={false} onClose={vi.fn()} />);
    const total = screen.getByLabelText("Total minutes");
    fireEvent.change(total, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Complete batch" }));
    expect(total).toBeRequired();
    expect(writes()).toEqual([]);
    fireEvent.change(total, { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Complete batch" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(sent()).toMatchObject({ actual_minutes: 0 });
  });
  it("batch minutes split by hand: an emptied job box sends nothing", () => {
    wrap(<BatchCompleteDialog batchId={3} jobs={[job(1), job(2)]} makerspaceId={7} typeId={2} unitLabel="g" hasPool={false} onClose={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Adjust the split by hand"));
    fireEvent.change(screen.getAllByLabelText("Minutes")[0], { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Complete batch" }));
    expect(writes()).toEqual([]);
  });
  it("out-of-service unit count: emptied sends nothing", () => {
    const issue = { id: 2, subject_type: "inventory_product", subject_id: 9, subject_label: "Drill", title: "Broken" } as unknown as IssueDetail;
    wrap(<ServiceStateDialog issue={issue} makerspaceId={4} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("How many units"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(writes()).toEqual([]);
  });
  it("sponsor tier order: emptied sends nothing", async () => {
    staffRequest.mockImplementation(async () => []);
    wrap(<TiersEditor makerspaceId={1} canRecord />);
    fireEvent.change(await screen.findByLabelText("New tier", { selector: "input" }), { target: { value: "Silver" } });
    fireEvent.change(screen.getByLabelText("Order"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Add tier" }));
    expect(writes()).toEqual([]);
  });
});
