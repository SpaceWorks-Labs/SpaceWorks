import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventOrdersList } from "../EventOrdersList";

// UIEB-EP: the staff orders list and its CSV export.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("../../paymentTestMode", () => ({ TestModeNotice: () => null }));

const order = (over: object = {}) => ({ id: 31, buyer_name: "Asha", total: "20.00", currency: "inr", status: "paid", payment_disputed: false,
  seats: [{ id: 1, status: "claimed", attendee_email: "a@example.com" }], ...over });
function show(results: unknown[], exportsOn = true) {
  api.staffRequest.mockResolvedValue({ count: results.length, next: null, previous: null, results });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EventOrdersList eventId={7} makerspaceId={3} exportsOn={exportsOn} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("ticket orders by state", () => {
  it("no orders: says so and offers no export", async () => {
    show([]);
    expect(await screen.findByText("No orders yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Download orders CSV" })).toBeDisabled();
  });
  it("a disputed payment is flagged and nothing is cancelled for the staff member", async () => {
    show([order({ payment_disputed: true })]);
    expect(await screen.findByText("Payment disputed")).toBeVisible();
    expect(screen.getByText("Paid")).toBeVisible();
  });
  it("unclaimed seats are listed with who they wait for, and a seat with no email says so", async () => {
    show([order({ seats: [{ id: 1, status: "unclaimed", attendee_email: "" }, { id: 2, status: "unclaimed", attendee_email: "b@example.com" }] })]);
    expect(await screen.findByText(/2 not claimed yet/)).toBeVisible();
    expect(screen.getByText("Waiting: no email yet, b@example.com")).toBeVisible();
  });
  it("exports switched off: no download button", async () => {
    show([order()], false);
    await screen.findByText(/Asha/);
    expect(screen.queryByRole("button", { name: "Download orders CSV" })).toBeNull();
  });
});

describe("orders CSV export", () => {
  it("asks the report endpoint for this event and says nothing was lost when it fails", async () => {
    show([order()]);
    await screen.findByText(/Asha/);
    api.staffRequest.mockRejectedValue(new Error("The export could not be estimated."));
    fireEvent.click(screen.getByRole("button", { name: "Download orders CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The export could not be estimated.");
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspace/3/reports/event-orders/export/estimate?subject_kind=event&subject_id=7&format=csv");
  });
  it("is disabled while the file is being prepared: one export per click", async () => {
    show([order()]);
    await screen.findByText(/Asha/);
    api.staffRequest.mockImplementation(async (path, options) => {
      if (path.includes("/estimate?")) return { row_count: 1, at_least: false, background_available: true };
      if (options?.method === "POST") return new Promise(() => undefined);
      return { results: [] };
    });
    fireEvent.click(screen.getByRole("button", { name: "Download orders CSV" }));
    const prepare = await screen.findByRole("button", { name: "Prepare CSV in background" });
    fireEvent.click(prepare);
    await waitFor(() => expect(prepare).toBeDisabled());
    expect(api.staffRequest.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1);
  });
});
