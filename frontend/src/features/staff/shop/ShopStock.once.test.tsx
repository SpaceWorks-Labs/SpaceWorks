/** stock-once L1: a restock whose answer was lost keeps its key when the dialog, or the whole screen, is opened again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import { AlreadySavedError, NetworkError, StructuredApiError } from "../../../lib/api/errors";
import type { ShopAccess } from "./shopAccess";
import { ShopStock } from "./ShopStock";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const variant = { id: 5, name: "Default", sku: "PEN", on_hand: 4, held: 0, available: 4, reorder_point: 0, archived_at: null };
let failure: Error | null;
let onHand: number;
beforeEach(() => {
  clearToasts();
  failure = new NetworkError();
  onHand = 4;
  staffRequest.mockReset().mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method !== "POST") return { count: 1, next: null, previous: null, results: [{ id: 2, name: "Pen", variants: [{ ...variant, on_hand: onHand }] }] };
    if (failure) throw failure;
    return variant;
  });
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <ShopStock makerspaceId={7} access={{ manage: true } as ShopAccess} />
</QueryClientProvider>);
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
const keys = () => posts().map(([, init]) => new Headers(init.headers).get("Idempotency-Key"));
async function restock(amount: string) {
  fireEvent.click(await screen.findByRole("button", { name: "Restock Pen" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByRole("spinbutton", { name: "How many arrived" }), { target: { value: amount } });
  const before = posts().length;
  fireEvent.click(dialog.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(posts()).toHaveLength(before + 1));
}
const close = async () => {
  await screen.findByRole("alert");
  fireEvent.click(within(screen.getByRole("dialog")).getAllByRole("button", { name: "Close" }).at(-1)!);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
};

it("sends the same key after the dialog was closed and opened again, and a new one after the success", async () => {
  show();
  await restock("8");
  await close();
  failure = null;
  await restock("8");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await restock("8");
  const [first, second, third] = keys();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(second).toBe(first);
  expect(third).not.toBe(first);
});

it("sends the same key after the screen was left, and loads the stock again after a lost answer", async () => {
  const view = show();
  await restock("8");
  await screen.findByRole("alert");
  await waitFor(() => expect(staffRequest.mock.calls.filter(([, init]) => init?.method !== "POST").length).toBeGreaterThan(1));
  view.unmount();
  show();
  await restock("8");
  expect(keys()[1]).toBe(keys()[0]);
});

it("r2 F2: after a lost answer the dialog shows the stock of now and says that it may be saved; a refusal does not", async () => {
  show();
  await screen.findByRole("button", { name: "Restock Pen" });
  onHand = 12;
  await restock("8");
  const dialog = within(screen.getByRole("dialog"));
  expect(await dialog.findByRole("alert")).toHaveTextContent(/^Your change may already be saved/);
  await waitFor(() => expect(dialog.getByText("On hand now:")).toHaveTextContent("On hand now: 12"));
  failure = new StructuredApiError(409, { detail: "Out of stock.", code: "other" });
  fireEvent.click(dialog.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(dialog.getByRole("alert")).toHaveTextContent(/^Out of stock\.$/));
});

it("r2 F1: a repeat keeps the amount and says that nothing was booked; the next press sends a new key", async () => {
  show();
  await restock("8");
  const dialog = within(screen.getByRole("dialog"));
  await dialog.findByRole("alert");
  failure = new AlreadySavedError("2026-12-21T09:30:00Z");
  fireEvent.click(dialog.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(dialog.getByRole("alert")).toHaveTextContent(/already saved on .* Nothing was booked now/));
  expect(dialog.getByRole("spinbutton", { name: "How many arrived" })).toHaveValue(8);
  failure = null;
  fireEvent.click(dialog.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const [first, second, third] = keys();
  expect(second).toBe(first);
  expect(third).not.toBe(first);
  expect(posts()[0][1].repeatIsError).toBe(true);
});
