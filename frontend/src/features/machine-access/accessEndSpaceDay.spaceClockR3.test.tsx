/** space-clock-r3 F1: "Access ends" is a day of the space, so access runs to 23:59 there whatever the reader's clock.
 *  Pacific/Chatham is +13:45 in December: 20 December 23:59 there is 2026-12-20T10:14Z. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../staff/StaffListContext";
import { MachineAccessGrantForm } from "./MachineAccessGrantForm";
import { RegisterMachineAccessBar } from "./RegisterMachineAccessBar";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), getMachines: vi.fn(), getMachineTypes: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("../staff/machinesApi", async original => ({ ...(await original<object>()), getMachines: api.getMachines, getMachineTypes: api.getMachineTypes }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 4, timezone: "Pacific/Chatham" } }}>{node}</StaffListContext.Provider>
</QueryClientProvider>);
const sent = () => JSON.parse(api.staffRequest.mock.calls.find(([, init]) => init?.method === "POST")![1].body);
const endField = () => screen.getByLabelText("Access ends (optional; through that day in Pacific/Chatham)");

it("gives access to the end of the space's day from the grant form", async () => {
  api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }], failed: [] });
  wrap(<MachineAccessGrantForm makerspaceId={4} targets={{ types: [], machines: [] }} fixed="type:2" preselected={[{ user_id: 5, name: "Ada" } as never]} />);
  fireEvent.change(endField(), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Give access" }));
  await waitFor(() => expect(sent()).toMatchObject({ expires_at: "2026-12-20T10:14:00.000Z" }));
});

it("gives access to the end of the space's day from the member register", async () => {
  api.staffRequest.mockResolvedValue({ granted: [{ id: 1 }], failed: [] });
  api.getMachines.mockResolvedValue({ results: [] });
  api.getMachineTypes.mockResolvedValue([{ id: 2, name: "Laser" }]);
  wrap(<RegisterMachineAccessBar makerspaceId={4} selected={[11]} onDone={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Give machine access to 1 selected" }));
  await screen.findByRole("option", { name: "Laser" });
  fireEvent.change(screen.getByLabelText("Machine or machine type"), { target: { value: "type:2" } });
  fireEvent.change(endField(), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Give access" }));
  await waitFor(() => expect(sent()).toMatchObject({ expires_at: "2026-12-20T10:14:00.000Z" }));
});
