import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { DonatePage } from "./DonatePage";

const { create, page } = vi.hoisted(() => ({ create: vi.fn(), page: vi.fn() }));
vi.mock("../../lib/charges", () => ({ chargesOn: () => true }));
vi.mock("./DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", path: (part: string) => "/m/lab/" + part }),
  DonationShell: ({ children }: { children: ReactNode }) => <main>{children}</main>,
}));
vi.mock("./donationsApi", async original => {
  const actual = await original<typeof import("./donationsApi")>();
  return { ...actual, signedIn: () => true, donationsApi: { ...actual.donationsApi, page, pledge: create } };
});

it("sends one request on double submit and reuses its key after a lost response", async () => {
  page.mockResolvedValue({ makerspace: "Lab", currency: "inr", minimum_amount: "10", suggested_amounts: ["500"],
    campaigns: [], recurring_available: true, online_available: false, tax_receipts_available: false });
  let reject!: (error: Error) => void;
  create.mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
  create.mockResolvedValueOnce({ id: 3, interval: "monthly" });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><DonatePage /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("radio", { name: "Every month" }));
  fireEvent.click(screen.getByRole("button", { name: "₹500.00" }));
  const form = screen.getByRole("form", { name: "Give to this space" });
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
  await act(async () => reject(new Error("Lost response")));
  await screen.findByRole("alert");
  fireEvent.submit(form);
  await waitFor(() => expect(create).toHaveBeenCalledTimes(2));
  expect(create.mock.calls[0][2]).toMatch(/^[0-9a-f-]{36}$/);
  expect(create.mock.calls[1]).toEqual(create.mock.calls[0]);
});
