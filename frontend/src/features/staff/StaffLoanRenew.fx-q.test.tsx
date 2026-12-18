import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffLoanRenew } from "./StaffLoanRenew";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest }));

it("uses the same renewal key after a lost response and a new key after success", async () => {
  staffRequest.mockRejectedValueOnce(new Error("No response")).mockResolvedValue({ renewal_count: 1 });
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><StaffLoanRenew makerspaceId={3} requestId={4} /></QueryClientProvider>);
  const renew = () => screen.getByRole("button", { name: "Renew loan" });
  const keyAt = (index: number) => staffRequest.mock.calls[index]?.[1].headers?.["Idempotency-Key"];

  fireEvent.click(renew());
  await screen.findByRole("alert");
  fireEvent.click(renew());
  await waitFor(() => expect(renew()).toBeEnabled());
  expect(staffRequest.mock.calls[0][0]).toBe("/admin/makerspace/3/loans/4/renew");
  expect(keyAt(0)).toMatch(/^[a-f\d-]{36}$/i);
  expect(keyAt(1)).toBe(keyAt(0));

  fireEvent.click(renew());
  await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(3));
  expect(keyAt(2)).not.toBe(keyAt(1));
});
