import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { AreaClaimsList } from "./AreaClaimsList";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<object>("../../../lib/api"), staffRequest: request }));

const claim = (id: number, label: string) => ({ id, payment_id: id, subject_label: label, amount: "5.00", currency: "inr", method: "upi",
  reference: "R" + id, paid_on: "2026-11-01", via_pay_link: false, status: "pending" });

it("pages the payment claims so claim 25 onward is reachable", async () => {
  request.mockImplementation(async (path: string) => path.includes("page=2")
    ? { count: 30, next: null, previous: "p", results: [claim(2, "Second claim")] }
    : { count: 30, next: "n", previous: null, results: [claim(1, "First claim")] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AreaClaimsList makerspaceId={3} /></QueryClientProvider>);
  expect(await screen.findByText(/First claim/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByText(/Second claim/)).toBeInTheDocument();
  await waitFor(() => expect(request).toHaveBeenCalledWith(expect.stringContaining("area-queue/claims?page=2")));
});
