import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { basketAmountUnclear } from "../events/ticketing/TicketShopPicker";
import { hostingRequestBody, EMPTY_HOSTING_FORM } from "../hosting/hostingForm";
import { quantityProblem, type EntryRow } from "../machine-consumables/entries";
import { detailsProblem, emptyDraft } from "../machine-jobs/jobDraft";
import { adjustPayload, adjustUnreadable, emptyAdjust } from "./panels/InventoryPanelShared";
import { ProcurementMoveModal } from "./panels/ProcurementMoveModal";
import { numberDraft } from "./shop/numberDraft";
import { formFromProduct, formProblem } from "./shop/productDraft";
import { validShopAmount } from "./shop/staffShopApi";

/** line-web-04b r6: boxes that keep their text; unreadable text is refused before it reaches a request. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
const UNREADABLE = "\u0000";
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ results: [] }); });

describe("moving bought items into stock", () => {
  const space = { id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false };
  const open = (kind: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ProcurementMoveModal item={{ id: 5, kind, name: "Bolts", quantity: 7 } as never} makerspace={space} onClose={vi.fn()} onMoved={vi.fn()} /></QueryClientProvider>);
  const moves = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");

  it("an emptied quantity stops the move; it is never booked as 1", async () => {
    open("hardware");
    const box = await screen.findByLabelText("Quantity");
    fireEvent.change(box, { target: { value: "" } });
    fireEvent.click(screen.getByText("Move"));
    expect(moves()).toHaveLength(0);
    fireEvent.change(box, { target: { value: "6" } });
    fireEvent.click(screen.getByText("Move"));
    await waitFor(() => expect(moves()).toHaveLength(1));
    expect(JSON.parse(moves()[0][1].body).quantity).toBe(6);
  });

  it("an emptied weight stops the move of a spool", async () => {
    open("printing");
    fireEvent.change(await screen.findByLabelText("Remaining weight (g)"), { target: { value: "" } });
    fireEvent.click(screen.getByText("Move"));
    expect(moves()).toHaveLength(0);
  });
});

it("a stock change that cannot be read is no change of 0", () => {
  expect(adjustUnreadable({ ...emptyAdjust, delta_lost: UNREADABLE })).toBe(true);
  expect(adjustUnreadable({ ...emptyAdjust, delta_lost: "1e1" })).toBe(true);
  expect(adjustUnreadable({ ...emptyAdjust, delta_available: "-2", delta_damaged: "" })).toBe(false);
  expect(adjustPayload({ ...emptyAdjust, delta_available: "-2" })).toMatchObject({ delta_available: -2, delta_damaged: 0 });
});

it("shop: limits, tax, prices and orders of display", () => {
  const form = { ...formFromProduct(), name: "Cap", variants: [{ ...formFromProduct().variants[0], price: "250" }] };
  expect(formProblem(form)).toBe("");
  expect(formProblem({ ...form, max_per_order: UNREADABLE })).toMatch(/Most per order/);
  expect(formProblem({ ...form, max_per_order: "1e3" })).toMatch(/Most per order/);
  expect(formProblem({ ...form, tax_percent: "1e1" })).toMatch(/tax rate/);
  expect(formProblem({ ...form, tax_percent: "18.5" })).toBe("");
  expect(numberDraft("1e3")).toBeNaN();
  expect(numberDraft("-2")).toBe(-2);
  expect(validShopAmount("1.000")).toBe(false);
  expect(validShopAmount("1.500", "kwd")).toBe(true);
  expect(validShopAmount("12.50", "usd")).toBe(true);
});

it("job requests: material amounts, copies and grams", () => {
  const row: EntryRow = { key: "sheet", name: "Plywood", unit: "g", attributes: {}, required: false };
  expect(quantityProblem(row, "1e3")).not.toBe("");
  expect(quantityProblem(row, UNREADABLE)).not.toBe("");
  expect(quantityProblem(row, "1.250")).toBe("");
  const printer = { is_printer: true } as never;
  const draft = { ...emptyDraft, title: "Bracket" };
  expect(detailsProblem(draft, printer, undefined)).toBe("");
  expect(detailsProblem({ ...draft, copies: "1e2" }, printer, undefined)).toMatch(/Copies/);
  expect(detailsProblem({ ...draft, grams: UNREADABLE }, printer, undefined)).toMatch(/grams/);
});

it("a pay-what-you-want amount that is unclear stops the order, and an untouched one does not", () => {
  const ticket = { id: 3, pricing_mode: "pwyw", amount: "5.00" } as never;
  const basket = (amount?: string) => ({ tickets: { 3: 1 }, amounts: amount === undefined ? {} : { 3: amount }, addons: {} }) as never;
  expect(basketAmountUnclear(basket("1.000"), [ticket], "usd")).toBe(true);
  expect(basketAmountUnclear(basket(""), [ticket], "usd")).toBe(true);
  expect(basketAmountUnclear(basket("7.50"), [ticket], "usd")).toBe(false);
  expect(basketAmountUnclear(basket(), [ticket], "usd")).toBe(false);
});

it("hosting requests send only a clear number of members", () => {
  expect(hostingRequestBody({ ...EMPTY_HOSTING_FORM, expected_members: "1e2" })).not.toHaveProperty("expected_members");
  expect(hostingRequestBody({ ...EMPTY_HOSTING_FORM, expected_members: "120" })).toMatchObject({ expected_members: 120 });
});
