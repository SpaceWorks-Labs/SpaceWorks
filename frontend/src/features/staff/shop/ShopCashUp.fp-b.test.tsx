import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ShopCashUp } from "./ShopCashUp";
import { formFromProduct, formProblem } from "./productDraft";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...await importOriginal<object>(), staffRequest }));
// A blocked money action with a reason stays focusable (aria-disabled); clicking it sends nothing (checked by `writes`).
const blocked = (button: HTMLElement) => { expect(button).toHaveAttribute("aria-disabled", "true"); fireEvent.click(button); };
const ready = (button: HTMLElement) => { expect(button).toBeEnabled(); expect(button).not.toHaveAttribute("aria-disabled"); };

it.each([["jpy", "100.50", "100"], ["kwd", "1.2501", "1.251"]])(
  "uses %s precision when opening and closing the cash drawer",
  async (currency, invalid, valid) => {
    let current: { id: number; status: string; currency: string; opening_float: string; expected_now: string } | undefined;
    const writes: unknown[] = [];
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/settings/")) return { currency };
      if (init?.method === "POST") {
        writes.push(JSON.parse(String(init.body)));
        if (path.endsWith("/close/")) return { ...current, status: "closed", expected_cash: valid, counted_cash: valid, variance: "0" };
        current = { id: 5, status: "open", currency, opening_float: valid, expected_now: valid };
        return current;
      }
      return { results: current ? [current] : [] };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><ShopCashUp makerspaceId={4} canManage onLeave={vi.fn()} /></QueryClientProvider>);
    const float = await screen.findByLabelText("Opening float");
    await waitFor(() => expect(client.getQueryData(["staff-shop", 4, "settings"])).toEqual({ currency }));
    const open = screen.getByRole("button", { name: "Open the drawer" });
    fireEvent.change(float, { target: { value: invalid } });
    blocked(open);
    fireEvent.change(float, { target: { value: valid } });
    ready(open);
    fireEvent.click(open);

    const count = await screen.findByLabelText("Counted cash");
    const close = screen.getByRole("button", { name: "Close and record the count" });
    fireEvent.change(count, { target: { value: invalid } });
    blocked(close);
    fireEvent.change(count, { target: { value: valid } });
    ready(close);
    fireEvent.click(close);
    await screen.findByText("Drawer closed");
    expect(writes).toEqual([{ opening_float: valid }, { counted_cash: valid, note: "" }]);
  },
);

it.each([["jpy", "100.50", "100"], ["kwd", "1.2501", "1.251"]])(
  "uses %s precision for variant prices",
  (currency, invalid, valid) => {
    const form = { ...formFromProduct(), name: "Kit" };
    const withPrice = (price: string) => ({ ...form, variants: [{ ...form.variants[0], price }] });
    expect(formProblem(withPrice(invalid), currency)).toMatch(/Every variant needs a price/);
    expect(formProblem(withPrice(valid), currency)).toBe("");
  },
);
