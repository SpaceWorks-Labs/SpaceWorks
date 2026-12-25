/** stock-once L1: a restock whose answer was lost keeps its key when the dialog, or the whole screen, is opened again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import type { ShopAccess } from "./shopAccess";
import { ShopStock } from "./ShopStock";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const variant = { id: 5, name: "Default", sku: "PEN", on_hand: 4, held: 0, available: 4, reorder_point: 0, archived_at: null };
let lose: boolean;
beforeEach(() => {
  clearToasts();
  lose = true;
  staffRequest.mockReset().mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method !== "POST") return { count: 1, next: null, previous: null, results: [{ id: 2, name: "Pen", variants: [variant] }] };
    if (lose) throw new TypeError("Failed to fetch");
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
  lose = false;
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
