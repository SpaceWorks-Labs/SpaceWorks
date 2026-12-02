import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BillingNoticeTemplatesEditor } from "./BillingNoticeTemplates";

const h = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./plansApi", () => ({ useSaveBillingSettings: () => ({ mutate: h.mutate, isPending: false }) }));
beforeEach(() => { h.mutate.mockReset(); });

it("edits tenant and operator wording separately and preserves placeholders", () => {
  render(<BillingNoticeTemplatesEditor templates={{ operator: { issued: { body: "Operator {amount} {currency}" } } }} />);
  const tenant = within(screen.getByRole("group", { name: "Space billing contacts" }));
  fireEvent.click(tenant.getByText("Invoice issued"));
  fireEvent.change(tenant.getByLabelText("Invoice issued: Subject"), { target: { value: "Invoice {number}" } });
  fireEvent.click(screen.getByRole("button", { name: "Save hosting notice wording" }));
  expect(h.mutate).toHaveBeenCalledWith({ notice_templates: {
    tenant: { issued: { subject: "Invoice {number}" } }, operator: { issued: { body: "Operator {amount} {currency}" } },
  } }, expect.any(Object));
});
