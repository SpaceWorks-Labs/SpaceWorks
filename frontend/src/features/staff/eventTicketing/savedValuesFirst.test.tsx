import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { EventRefundPolicyForm } from "./EventRefundPolicyForm";
import { EventSalesRules } from "./EventSalesRules";

vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const mount = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

it.each([["sales rules", <EventSalesRules key="s" eventId={4} transfers />], ["refund policy", <EventRefundPolicyForm key="r" eventId={4} />]])(
  "offers no %s form until the saved values load, and Retry when they do not (F7)", async (_name, form) => {
    vi.mocked(staffRequest).mockReturnValueOnce(new Promise(() => {}));
    const loading = mount(form);
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
    loading.unmount();
    vi.mocked(staffRequest).mockRejectedValue(new StructuredApiError(503, { code: "unavailable", detail: "Settings are unavailable." }));
    mount(form);
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByRole("button", { name: /retry|try again/i })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
  });

it("keeps the saved booking fee when only the order size changes (F7)", async () => {
  const saved = { booking_fee_fixed: "25.00", booking_fee_bps: 150, max_tickets_per_order: 4, transfers_allowed: true, type_changes_allowed: false, transfer_cutoff_hours: 12 };
  vi.mocked(staffRequest).mockResolvedValue(saved);
  mount(<EventSalesRules eventId={4} transfers />);
  fireEvent.change(await screen.findByLabelText("Most tickets in one order"), { target: { value: "6" } });
  fireEvent.click(screen.getByRole("button", { name: "Save sales rules" }));
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
  const call = vi.mocked(staffRequest).mock.calls.find(([, init]) => init?.method === "PUT")!;
  expect(JSON.parse(String(call[1]?.body))).toEqual({ max_tickets_per_order: 6 });
});

it("says beside the transfer switch that an event with approval passes no ticket on (decision 2361)", async () => {
  const saved = { booking_fee_fixed: "0.00", booking_fee_bps: 0, max_tickets_per_order: 4, transfers_allowed: true, type_changes_allowed: false, transfer_cutoff_hours: 0 };
  vi.mocked(staffRequest).mockResolvedValue(saved);
  mount(<EventSalesRules eventId={4} transfers approval />);
  expect(await screen.findByLabelText("Attendees may pass their ticket to someone else")).toHaveAccessibleDescription(/needs approval, so tickets can't be passed on/);
  cleanup();
  mount(<EventSalesRules eventId={4} transfers />);
  expect(await screen.findByLabelText("Attendees may pass their ticket to someone else")).not.toHaveAccessibleDescription();
});
