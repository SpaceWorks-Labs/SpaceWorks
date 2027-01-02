import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { LedgerEntriesSection } from "./LedgerEntriesSection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const access = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };
const entry = {
  id: 7, kind: "expense", domain: "events", machine_type_id: null, machine_type_label: "", event_id: 42, category: "prize",
  method: "cash", account: "cash", amount: "10.00", currency: "INR", entry_date: "2026-12-01", description: "Prize: Best build",
  counterparty: "", reference: "", has_receipt: false, receipt_kind: "", voided_at: null, void_reason: "",
};

it("sends a prize payout to its own undo and offers Void only for an entry that has none", async () => {
  staffRequest.mockResolvedValue({ count: 2, next: null, previous: null, results: [
    { ...entry, undo_path: "/admin/events?event=42&eventTab=judging" }, { ...entry, id: 8, description: "Glue", undo_path: "" }] });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <LedgerEntriesSection makerspaceId={3} access={access} /></QueryClientProvider></MemoryRouter>);
  const [prize, glue] = await screen.findAllByRole("listitem");
  expect(within(prize).getByRole("link", { name: "Undo in the event" })).toHaveAttribute("href", "/admin/events?event=42&eventTab=judging");
  expect(within(prize).queryByRole("button", { name: "Void" })).toBeNull();
  expect(within(glue).getByRole("button", { name: "Void" })).toBeEnabled();
  expect(within(glue).queryByRole("link")).toBeNull();
});
