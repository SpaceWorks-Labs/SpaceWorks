import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CreateInvoiceDialog } from "./InvoiceDialogs";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));

const card = (id: number, name: string) => ({ id, name, slug: `s${id}` });
const FIRST_PAGE = Array.from({ length: 24 }, (_, index) => card(index + 1, `Space ${index + 1}`));

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("search=zeta")) return { count: 1, next: null, previous: null, results: [card(30, "Zeta Lab")] };
    return { count: 30, next: "page=2", previous: null, results: FIRST_PAGE };
  });
});

describe("New invoice: the space picker reaches every space (UX-D P1)", () => {
  it("says the list is partial and finds a space beyond the first page by name", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CreateInvoiceDialog onClose={() => {}} /></QueryClientProvider>);
    expect(await screen.findByText("Showing 24 of 30 spaces. Type part of a name to find the others.")).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Zeta Lab" })).toBeNull();
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a space" }), { target: { value: "zeta" } });
    expect(await screen.findByRole("option", { name: "Zeta Lab" })).toBeInTheDocument();
    expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("search=zeta"), {}, "platform");
    fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "30" } });
    // Clearing the search keeps the chosen space selectable, so the choice is not silently lost.
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a space" }), { target: { value: "" } });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Space" })).toHaveValue("30"));
    expect(screen.getByRole("option", { name: "Zeta Lab" })).toBeInTheDocument();
  });

  it("translates the payment methods it offers when recording a payment", async () => {
    const { RecordPaymentDialog } = await import("./InvoiceDialogs");
    render(<QueryClientProvider client={new QueryClient()}><RecordPaymentDialog onClose={() => {}} invoice={{ id: 5, number: "INV-5",
      makerspace_name: "North Lab", amount_minor: 2500, currency: "USD" } as never} /></QueryClientProvider>);
    expect(screen.getByRole("option", { name: "Bank transfer" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Card (offline)" })).toBeInTheDocument();
  });

  it("blocks an overflowing invoice and sends one request for a repeated valid submit", async () => {
    const onClose = vi.fn();
    render(<QueryClientProvider client={new QueryClient()}><CreateInvoiceDialog onClose={onClose} /></QueryClientProvider>);
    await screen.findByRole("option", { name: "Space 1" });
    fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Hosting" } });
    const amount = screen.getByLabelText("Amount");
    fireEvent.change(amount, { target: { value: "21474836.48" } });
    const create = screen.getByRole<HTMLButtonElement>("button", { name: "Create invoice" });
    const form = create.form!;
    expect(create).toBeDisabled();
    expect(amount).toHaveAccessibleDescription(/Enter an amount up to/);
    fireEvent.submit(form);
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.change(amount, { target: { value: "21474836.47" } });
    expect(create).toBeEnabled();
    act(() => { fireEvent.submit(form); fireEvent.submit(form); });
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    const writes = staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(writes).toHaveLength(1);
    expect(JSON.parse(String(writes[0][1]?.body))).toMatchObject({ amount_minor: 2147483647, currency: "USD" });
  });
});
