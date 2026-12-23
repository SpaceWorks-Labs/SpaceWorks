/** screens-04 F8: saving one billing form keeps what was typed in the other. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BillingSettingsSection } from "./BillingSettingsSection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

it("keeps an unsaved notice when the billing settings above it are saved", async () => {
  let stored = { auto_enforce_enabled: false, grace_days: 3, online_billing_switch: false, provider: "", razorpay_key_id: "", notice_templates: {}, updated_at: "2026-12-01T00:00:00Z" };
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method) stored = { ...stored, ...JSON.parse(String(init.body)), updated_at: "2026-12-02T00:00:00Z" };
    return stored;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BillingSettingsSection /></QueryClientProvider>);
  const notice = (await screen.findAllByLabelText("Overdue: Subject", { selector: "textarea" }))[0];
  fireEvent.change(notice, { target: { value: "Please pay {number}" } });
  fireEvent.change(screen.getByLabelText("Grace days after the due date"), { target: { value: "9" } });
  fireEvent.click(screen.getByRole("button", { name: "Save billing settings" }));
  await waitFor(() => expect(stored.grace_days).toBe(9));
  await waitFor(() => expect(screen.getByRole("button", { name: "Save billing settings" })).toBeEnabled());
  expect(screen.getAllByLabelText("Overdue: Subject", { selector: "textarea" })[0]).toHaveValue("Please pay {number}");
  expect(screen.getByLabelText("Grace days after the due date")).toHaveValue(9);
  fireEvent.click(screen.getByRole("button", { name: "Save hosting notice wording" }));
  await waitFor(() => expect(stored.notice_templates).toEqual({ tenant: { overdue: { subject: "Please pay {number}" } } }));
});
