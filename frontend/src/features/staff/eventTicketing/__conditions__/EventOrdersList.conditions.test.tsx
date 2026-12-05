import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventOrdersList } from "../EventOrdersList";

// UIEB-EP: the staff orders list and its CSV export. Mocked at `staffRequest` and `staffRequestBlob`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, staffRequestBlob: api.staffRequestBlob }));
vi.mock("../../paymentTestMode", () => ({ TestModeNotice: () => null }));

const order = (over: object = {}) => ({ id: 31, buyer_name: "Asha", total: "20.00", currency: "inr", status: "paid", payment_disputed: false,
  seats: [{ id: 1, status: "claimed", attendee_email: "a@example.com" }], ...over });
function show(results: unknown[], exportsOn = true) {
  api.staffRequest.mockResolvedValue({ count: results.length, next: null, previous: null, results });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EventOrdersList eventId={7} makerspaceId={3} exportsOn={exportsOn} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequestBlob.mockReset(); URL.createObjectURL = vi.fn(() => "blob:x"); URL.revokeObjectURL = vi.fn(); });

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
    api.staffRequestBlob.mockRejectedValue(new Error("boom"));
    await screen.findByText(/Asha/);
    fireEvent.click(screen.getByRole("button", { name: "Download orders CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The orders CSV could not be prepared. Try again.");
    expect(api.staffRequestBlob).toHaveBeenCalledWith("/admin/makerspace/3/reports/event-orders/export?subject_kind=event&subject_id=7&format=csv");
  });
  it("is disabled while the file is being prepared: one export per click", async () => {
    show([order()]);
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequestBlob.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    await screen.findByText(/Asha/);
    fireEvent.click(screen.getByRole("button", { name: "Download orders CSV" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Preparing CSV/ })).toBeDisabled());
    expect(api.staffRequestBlob).toHaveBeenCalledTimes(1);
    finish(new Blob(["x"]));
  });
});
