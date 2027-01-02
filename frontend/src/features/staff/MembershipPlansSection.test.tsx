import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { MembershipPlansSection, validatePlanForm } from "./MembershipPlansSection";
import { MemberTermsDialog } from "./MemberTermsDialog";
import type { MembershipPlan, MembershipTerm } from "./membershipPlansApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const plans: MembershipPlan[] = [
  { id: 1, name: "Monthly maker", interval: "monthly", custom_days: null, amount: "30.00", currency: "usd", is_active: true, created_at: "2026-08-01T00:00:00Z", updated_at: "2026-08-01T00:00:00Z" },
  { id: 2, name: "Summer pass", interval: "custom_days", custom_days: 90, amount: "75.00", currency: "usd", is_active: false, created_at: "2026-08-01T00:00:00Z", updated_at: "2026-08-01T00:00:00Z" },
];

const terms: MembershipTerm[] = [
  { id: 5, membership: 11, plan: 1, plan_name: "Monthly maker", starts_at: "2026-08-01T00:00:00Z", ends_at: "2026-09-01T00:00:00Z", status: "active", renewal_payment: 3, created_by: 1, created_at: "2026-08-01T00:00:00Z" },
  { id: 4, membership: 11, plan: 1, plan_name: "Monthly maker", starts_at: "2026-07-01T00:00:00Z", ends_at: "2026-08-01T00:00:00Z", status: "expired", renewal_payment: 2, created_by: 1, created_at: "2026-07-01T00:00:00Z" },
];

function route(path: string, options?: RequestInit) {
  if (options?.method === "POST" || options?.method === "PATCH") return Promise.resolve({ ...plans[0], id: 9 });
  if (path.endsWith("/membership-plans")) return Promise.resolve(plans);
  if (path.endsWith("/terms")) return Promise.resolve(terms);
  return Promise.resolve([]);
}

function wrap(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(route);
});

describe("MembershipPlansSection", () => {
  it("lists plans with their interval and price and creates a new one", async () => {
    const { container } = wrap(<MembershipPlansSection makerspaceId={7} />);

    expect(await screen.findByText("Monthly maker")).toBeVisible();
    expect(screen.getByText(/Every 90 days/)).toBeVisible();
    expect(screen.getByText("Inactive")).toBeVisible();

    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), { target: { value: "Yearly" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Interval" }), { target: { value: "yearly" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Amount" }), { target: { value: "300" } });
    fireEvent.click(screen.getByRole("button", { name: "Create plan" }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspaces/7/membership-plans",
      {
        method: "POST",
        body: JSON.stringify({ name: "Yearly", interval: "yearly", custom_days: null, amount: "300", currency: "usd", is_active: true,
          auto_renew: true, renewal_open_days: 7, renewal_grace_days: 0, renewal_retries: 0, reminder_days_before: [1, 7, 14], reminder_days_after: [], sort_order: 0 }),
      },
    ));

    await expectNoA11yViolations(container);
  });

  // persona-fx-membership F1 and F7.
  it("starts a new plan in the space's currency, set to charge renewals, and warns while the space switch is off", async () => {
    staffRequest.mockImplementation((path: string, options?: RequestInit) =>
      path.endsWith("/currency") ? Promise.resolve({ default_currency: "eur" }) : route(path, options));
    wrap(<MembershipPlansSection makerspaceId={7} />);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Currency" })).toHaveValue("eur"));
    expect(screen.getByRole("checkbox", { name: "Charge the renewal automatically before the term ends" })).toBeChecked();
    expect(screen.getByText(/Automatic membership renewal is off in this space/)).toBeVisible();
  });

  it("shows no renewal warning while the space switch is on", async () => {
    wrap(<MembershipPlansSection makerspaceId={7} features={["membership.auto_renew"]} />);
    await screen.findByText("Monthly maker");
    expect(screen.queryByText(/Automatic membership renewal is off/)).not.toBeInTheDocument();
  });

  // screens-01b-r2 F6 and decision 2272.
  it("takes a decimal comma and refuses a thousands separator in every plan price", async () => {
    wrap(<MembershipPlansSection makerspaceId={7} features={["membership.plan_rules"]} />);
    await screen.findByRole("textbox", { name: "Plan name" });
    const box = (name: string) => screen.getByRole("textbox", { name: new RegExp(`^${name}`) });
    fireEvent.change(box("Plan name"), { target: { value: "Yearly" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Currency" }), { target: { value: "eur" } });
    fireEvent.change(box("Amount"), { target: { value: "1,500" } });
    fireEvent.click(screen.getByRole("button", { name: "Create plan" }));
    expect(await screen.findByText(/^Enter the amount like 1500\.00, without a thousands separator/)).toBeVisible();
    fireEvent.change(box("Amount"), { target: { value: "12,50" } });
    fireEvent.change(box("Renewal price"), { target: { value: "10,5" } });
    fireEvent.change(box("Joining fee"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Create plan" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([, options]) => options?.method === "POST")).toBe(true));
    const posts = staffRequest.mock.calls.filter(([, options]) => options?.method === "POST");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(String(posts[0][1].body))).toMatchObject({ amount: "12.50", renewal_amount: "10.5", joining_fee: "3", currency: "eur" });
  });

  it("edits an existing plan through PATCH and toggles activity", async () => {
    wrap(<MembershipPlansSection makerspaceId={7} />);
    await screen.findByText("Monthly maker");

    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[1]);
    expect(screen.getByRole("form", { name: "Edit plan Summer pass" })).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: /Custom days/ }), { target: { value: "120" } });
    fireEvent.click(screen.getByRole("button", { name: "Save plan" }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/membership-plans/2",
      expect.objectContaining({ method: "PATCH", body: expect.stringContaining('"custom_days":120') }),
    ));

    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/membership-plans/1",
      { method: "PATCH", body: JSON.stringify({ is_active: false }) },
    ));
  });

  it("opens a plan where it was pressed and asks before losing changes (screens-01b F11)", async () => {
    wrap(<MembershipPlansSection makerspaceId={7} />);
    await screen.findByText("Monthly maker");
    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), { target: { value: "Half typed" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[1]);
    const ask = screen.getByRole("dialog", { name: "Leave the new plan unsaved?" });
    fireEvent.click(within(ask).getByRole("button", { name: "Discard changes" }));

    const drawer = await screen.findByRole("dialog", { name: "Edit plan Summer pass" });
    const name = within(drawer).getByRole("textbox", { name: "Plan name" });
    expect(name).toHaveValue("Summer pass");
    fireEvent.change(name, { target: { value: "Summer pass 2" } });
    fireEvent.keyDown(name, { key: "Escape" });
    expect(screen.getByText("You have unsaved changes to this plan. They will be lost.")).toBeVisible();
    expect(within(drawer).getByRole("textbox", { name: "Plan name" })).toHaveValue("Summer pass 2");
  });

  it("validates like the serializer", () => {
    const base = { name: "x", interval: "monthly" as const, custom_days: "", amount: "1.00", currency: "usd", is_active: true };
    expect(validatePlanForm(base)).toBeNull();
    expect(validatePlanForm({ ...base, interval: "custom_days" })).toMatch(/whole number of days/);
    expect(validatePlanForm({ ...base, currency: "dollars" })).toMatch(/ISO 4217/);
    expect(validatePlanForm({ ...base, amount: "1.9999" })).toMatch(/decimals/);
  });
});

describe("MemberTermsDialog", () => {
  it("lists candidate credits and submits the staff selection after confirmation", async () => {
    let waiting = true;
    staffRequest.mockImplementation((path: string, options?: RequestInit) => {
      if (path.endsWith("/cancel")) {
        waiting = false;
        return Promise.resolve({ ...terms[0], renewal_credit_review: null });
      }
      if (path.endsWith("/terms")) return Promise.resolve([{ ...terms[0], renewal_credit_review: waiting ? {
        requested_at: "2026-08-01T00:00:00Z", can_resolve: true,
        candidates: [{ id: 13, amount: "7.50", currency: "usd", applied_at: "2026-08-01T00:00:00Z" }],
      } : null }]);
      return route(path, options);
    });
    wrap(<MemberTermsDialog makerspaceId={7} membershipId={11} memberName="Ada Lovelace" onClose={vi.fn()} />);

    const credit = await screen.findByRole("checkbox", { name: /Credit 13/ });
    expect(screen.getByText("Renewal cancellation needs credit review")).toBeVisible();
    expect(screen.getByRole("button", { name: "Restore verified credits" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(credit);
    fireEvent.click(screen.getByRole("button", { name: "Restore verified credits" }));
    const confirmation = screen.getByRole("dialog", { name: "Restore the selected credits?" });
    fireEvent.click(within(confirmation).getByRole("button", { name: "Restore credits" }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/membership-terms/5/cancel", {
      method: "POST", body: JSON.stringify({ credit_review: { credit_ids: [13], currency: "usd" } }),
    }));
    await waitFor(() => expect(screen.queryByText("Renewal cancellation needs credit review")).not.toBeInTheDocument());
  });

  it("shows the member's terms, starts a new one on the chosen plan and cancels the active one", async () => {
    const onClose = vi.fn();
    const { container } = wrap(
      <MemberTermsDialog makerspaceId={7} membershipId={11} memberName="Ada Lovelace" onClose={onClose} />,
    );

    expect(await screen.findByRole("dialog")).toBeVisible();
    // Decision 1121: term states read as words, not raw enums.
    expect(await screen.findByText("Expired")).toBeVisible();
    // Only the active plan is offered; the inactive Summer pass is not.
    expect(screen.getByRole("combobox", { name: "Plan" })).not.toHaveTextContent("Summer pass");

    expect(screen.getByRole("button", { name: "Start term" })).toBeDisabled();
    fireEvent.change(screen.getByRole("combobox", { name: "Plan" }), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Start term" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/memberships/11/terms",
      { method: "POST", body: JSON.stringify({ plan_id: 1 }) },
    ));

    fireEvent.click(screen.getByRole("button", { name: "Cancel term" }));
    // Decision 1121: cancelling a term confirms first and says what it changes.
    expect(screen.getByRole("dialog", { name: "Cancel this term?" })).toHaveTextContent("The membership term ends now");
    fireEvent.click(within(screen.getByRole("dialog", { name: "Cancel this term?" })).getByRole("button", { name: "Cancel term" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/membership-terms/5/cancel",
      { method: "POST" },
    ));

    await expectNoA11yViolations(container);
  });
});

it("hides the plan SAC field when billing.plan_sac is off", async () => {
  const show = (features: string[]) => <MembershipPlansSection makerspaceId={7} features={features} />;
  const view = wrap(show(["billing.tax"]));
  expect(await screen.findByRole("textbox", { name: "Plan name" })).toBeVisible();
  expect(screen.queryAllByRole("textbox", { name: "SAC code (optional)" })).toHaveLength(0);
  view.unmount();

  wrap(show(["billing.tax", "billing.plan_sac"]));
  expect(await screen.findByRole("textbox", { name: "SAC code (optional)" })).toBeVisible();
});

it("does not say that a space has no plans when they could not be loaded", async () => {
  let down = true;
  staffRequest.mockImplementation((path: string, options?: RequestInit) =>
    down && path.endsWith("/membership-plans") ? Promise.reject(new Error("offline")) : route(path, options));
  wrap(<MemberTermsDialog makerspaceId={7} membershipId={11} memberName="Ada Lovelace" onClose={vi.fn()} />);
  expect(await screen.findByText(/Couldn't load the membership plans/)).toBeVisible();
  expect(screen.queryByText("No active plans")).toBeNull();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("option", { name: /Monthly maker/ })).toBeInTheDocument();
});
