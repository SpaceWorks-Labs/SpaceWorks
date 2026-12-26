import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { answers } from "../../test/lostAnswers";
import { LedgerEntryForm } from "./LedgerEntryForm";

const { staffRequest, uploadToStorage } = vi.hoisted(() => ({ staffRequest: vi.fn(), uploadToStorage: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../lib/storageUpload", async original => ({ ...(await original<object>()), uploadToStorage }));

const PATH = "/admin/makerspace/1/finance/entries";
const access = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };
const record = () => fireEvent.click(screen.getByRole("button", { name: "Record" }));

it("money-once: the same entry after a lost answer keeps its key and its receipt; a repeat books nothing and the next press is new", async () => {
  uploadToStorage.mockResolvedValue(new Response(null, { status: 204 }));
  let receipts = 0;
  const sent = answers(staffRequest, PATH, ["lost", "repeat", {}], () => ({ receipt_id: ++receipts, id: receipts, evidence_id: receipts,
    method: "PUT", upload_url: "https://files.example/x", headers: {} }));
  const client = new QueryClient();
  const refresh = vi.spyOn(client, "invalidateQueries");
  const onClose = vi.fn();
  render(<QueryClientProvider client={client}><LedgerEntryForm makerspaceId={1} access={access} onClose={onClose} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "120" } });
  fireEvent.change(screen.getByLabelText("What it was for"), { target: { value: "Filament" } });
  fireEvent.change(screen.getByLabelText(/^Receipt photo or PDF/), { target: { files: [new File(["x"], "bill.pdf", { type: "application/pdf" })] } });
  record();
  expect(await screen.findByRole("alert")).toHaveTextContent(/^Your change may already be saved/);
  expect(refresh).toHaveBeenCalled();
  record();
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/already saved on .* Nothing was booked now/));
  expect(screen.getByLabelText("Amount")).toHaveValue("120");
  expect(sent.keys()[1]).toBe(sent.keys()[0]);
  expect(sent.bodies()[1]).toEqual(sent.bodies()[0]);
  expect(uploadToStorage).toHaveBeenCalledTimes(1);
  record();
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(sent.keys()[2]).not.toBe(sent.keys()[0]);
  expect(uploadToStorage).toHaveBeenCalledTimes(2);
});
