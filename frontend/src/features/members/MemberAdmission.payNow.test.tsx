import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { MemberAdmission } from "./MemberAdmission";

vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), memberRequest: vi.fn(() => new Promise(() => undefined)) }));

const show = (online: boolean) => render(<QueryClientProvider client={new QueryClient()}><MemberAdmission makerspaceId={7}
  request={{ id: 21, state: "awaiting_payment", admission_payment: { id: 41, status: "pending", amount: "20.00", currency: "usd", online_payment_available: online } }} /></QueryClientProvider>);

// persona-fx-membership F13: one tap from the card to checkout, only where a payment rail takes it.
it("starts checkout from the awaiting-payment card", async () => {
  show(true);
  fireEvent.click(screen.getByRole("button", { name: "Pay now" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/payments/41/checkout", { method: "POST" }));
});

it("offers no payment button without online payments", () => {
  show(false);
  expect(screen.queryByRole("button", { name: "Pay now" })).toBeNull();
});
