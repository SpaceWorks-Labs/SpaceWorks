/** screens-02b-r3 F1: a price page left open never puts back what a colleague changed. */
import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { createQueryClient } from "../../../lib/queryClient";
import { MachineTypesPanel } from "./MachineTypesPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));
vi.mock("../priceDrop/usePriceDropCheck", () => ({ usePriceDropCheck: () => ({ check: async () => true, dialog: null, checking: false }) }));

const types = { count: 1, next: null, previous: null, results: [{ id: 9, name: "Laser", slug: "laser", icon: "", is_builtin: true, makerspace: null, capability_config: {} }] };

it("a machine type price says which price it was built on, and follows the server after the save", async () => {
  let row = { machine_type_id: 9, rate_per_unit: "1.00", flat_fee: "0.00", payment_enabled: true, updated_at: "t1" };
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PUT") { const { expected_updated_at: seen, ...next } = JSON.parse(String(init.body)); if (seen !== row.updated_at) throw new StructuredApiError(409, { code: "stale_version", detail: "Someone changed this." }); return (row = { ...row, ...next, updated_at: "t3" }); }
    return String(path).includes("machine-type-pricing") ? { currency: "USD", results: [row] } : types;
  });
  render(<QueryClientProvider client={createQueryClient()}><MachineTypesPanel makerspaceId={1} canConfigureMachineTypes /></QueryClientProvider>);
  const flat = await screen.findByLabelText(/Flat fee/);
  fireEvent.change(flat, { target: { value: "5" } });
  row = { ...row, rate_per_unit: "4.00", updated_at: "t2" };
  fireEvent.click(screen.getByRole("button", { name: "Save pricing", hidden: true }));
  await waitFor(() => expect(screen.getByLabelText(/Rate per unit/)).toHaveValue(4));
  expect(screen.getByLabelText(/Flat fee/)).toHaveValue(5);
  fireEvent.click(screen.getByRole("button", { name: "Save pricing", hidden: true }));
  await screen.findByText("Pricing saved.");
  expect(row).toMatchObject({ rate_per_unit: "4.00", flat_fee: "5" });
});
