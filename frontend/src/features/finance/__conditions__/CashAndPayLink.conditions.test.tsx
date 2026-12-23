import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { CashHandoverDialog, type Holder } from "../CashHandoverDialog";
import { PayLinkDialog } from "../PayLinkDialog";
import { ownStatus } from "../../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const holder: Holder = { collector_id: 5, collector: "Asha", currency: "usd", cash_in_hand: "40.00" };

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("record a cash hand-over (CashHandoverDialog)", () => {
  it("prefills what the collector holds, warns when more is entered, and sends a valid amount once", async () => {
    const onDone = vi.fn();
    wrap(<CashHandoverDialog makerspaceId={1} holder={holder} onClose={vi.fn()} onDone={onDone} />);
    const amount = screen.getByLabelText(/Amount/);
    expect(amount).toHaveValue("40.00");
    fireEvent.change(amount, { target: { value: "55" } });
    expect(screen.getByText(/More than they hold on record/)).toBeInTheDocument();
    fireEvent.change(amount, { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Record hand-over" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });
  it("an invalid amount keeps the button off", () => {
    wrap(<CashHandoverDialog makerspaceId={1} holder={holder} onClose={vi.fn()} onDone={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "0" } });
    expect(screen.getByText(/above zero/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record hand-over" })).toBeDisabled();
  });
  it("collector_invalid reads in plain words and the dialog stays open", async () => {
    staffRequest.mockRejectedValue(apiError(400, { code: "collector_invalid" }));
    const onClose = vi.fn();
    wrap(<CashHandoverDialog makerspaceId={1} holder={holder} onClose={onClose} onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Record hand-over" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no longer records payments in this space");
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("create a pay link (PayLinkDialog)", () => {
  it("creates a link and shows it, with the emailed note only when it was emailed", async () => {
    staffRequest.mockResolvedValue({ url: "https://pay.example/x", expires_at: "2026-12-31T00:00:00Z", emailed: true });
    wrap(<PayLinkDialog makerspaceId={1} paymentId={9} label="Deposit" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    expect(await screen.findByText("https://pay.example/x")).toBeInTheDocument();
    expect(ownStatus()).toHaveTextContent("The link was emailed.");
  });
  it("a refusal shows inside the dialog and the form stays for a retry", async () => {
    staffRequest.mockRejectedValue(apiError(409, { detail: "This charge is already paid." }));
    wrap(<PayLinkDialog makerspaceId={1} paymentId={9} label="Deposit" onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create link" })).toBeEnabled();
  });
});
