import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DeclareLostDialog } from "./DeclareLostDialog";
import type { HardwareRequest } from "./Queues";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const row = { id: 12, items: [{ id: 3, product_id: 8, product_name: "Cordless drill", issued_quantity: 1, returned_quantity: 0,
  damaged_quantity: 0, missing_quantity: 0 }] } as unknown as HardwareRequest;

it("declares a tool lost with a reason and remark and no photo (decision 2129)", async () => {
  staffRequest.mockResolvedValue({ id: 12 });
  const onDone = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <DeclareLostDialog row={row} open makerspaceId={7} onClose={vi.fn()} onDone={onDone} /></QueryClientProvider>);
  expect(screen.getByLabelText(/Cordless drill · 1 still out/)).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Declare lost" }));
  expect(await screen.findByText("Add a remark: what happened and who was contacted.")).toBeVisible();
  expect(staffRequest).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "stolen" } });
  fireEvent.change(screen.getByLabelText("Remark"), { target: { value: "Taken from the bike rack." } });
  fireEvent.click(screen.getByRole("button", { name: "Declare lost" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/requests/12/declare-lost", { method: "POST",
    body: JSON.stringify({ reason: "stolen", remark: "Taken from the bike rack.", item_ids: [3] }) }));
  await waitFor(() => expect(onDone).toHaveBeenCalled());
});

it("does not carry one request's refusal to the next (screens-02a F21)", async () => {
  staffRequest.mockReset().mockRejectedValue(new Error("Already declared."));
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const dialog = (next: HardwareRequest) => <QueryClientProvider client={client}><DeclareLostDialog row={next} open makerspaceId={7} onClose={vi.fn()} onDone={vi.fn()} /></QueryClientProvider>;
  const view = render(dialog(row));
  fireEvent.change(screen.getByLabelText("Remark"), { target: { value: "Taken from the bike rack." } });
  fireEvent.click(screen.getByRole("button", { name: "Declare lost" }));
  expect(await screen.findByText("Already declared.")).toBeInTheDocument();
  view.rerender(dialog({ ...row, id: 13 }));
  await waitFor(() => expect(screen.queryByText("Already declared.")).toBeNull());
});
