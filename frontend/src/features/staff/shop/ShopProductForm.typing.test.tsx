import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { formFromProduct, keepTypedProduct } from "./productDraft";
import { ShopProductForm } from "./ShopProductForm";
import { shopAccess } from "./shopAccess";
import type { ShopProduct } from "./staffShopApi";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
vi.mock("../eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));
const variant = (id: number, name: string) => ({ id, name, price: "5.00", sort_order: 0, options: {}, on_hand: 0, held: 0, available: 0, archived_at: null });
const product = (name: string, variants = [variant(7, "Small")]) => ({ id: 3, name, kind: "merch", category: "", unit: "", description: "", sort_order: 0, components: [],
  image_url: "", archived_at: null, created_at: "x", updated_at: "x", variants }) as unknown as ShopProduct;

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

it("keeps what is typed while a save runs, and never adds the new variant twice (screens-04 L3)", async () => {
  let stored = product("Mug");
  let finish!: (saved: ShopProduct) => void;
  const sent: { name: string; variants: { id?: number; name: string }[] }[] = [];
  vi.mocked(staffRequest).mockImplementation(((path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      sent.push(JSON.parse(String(init.body)));
      return new Promise(resolve => { finish = saved => { stored = saved; (resolve as (value: ShopProduct) => void)(saved); }; });
    }
    return Promise.resolve(path.includes("settings") ? { currency: "usd" } : path.includes("/3") ? stored : []);
  }) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })}>
    <ShopProductForm makerspaceId={4} productId={3} onDone={vi.fn()}
      access={shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] })} /></QueryClientProvider>);
  const names = () => screen.getAllByRole("textbox", { name: "Name" });
  await screen.findByDisplayValue("Mug");
  fireEvent.click(screen.getByRole("button", { name: /Add (a )?variant/ }));
  fireEvent.change(names().at(-1)!, { target: { value: "Large" } });
  fireEvent.change(screen.getAllByRole("spinbutton", { name: "Price" }).at(-1)!, { target: { value: "8" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  fireEvent.change(screen.getByRole("textbox", { name: "Description" }), { target: { value: "Dishwasher safe" } });
  await act(async () => finish(product("Mug", [variant(7, "Small"), { ...variant(8, "Large"), price: "8.00" }])));
  expect(screen.getByRole("textbox", { name: "Description" })).toHaveValue("Dishwasher safe");
  expect(screen.queryByText("Saved.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1].variants.map(row => row.id)).toEqual([7, 8]);
  await act(async () => finish({ ...product("Mug", [variant(7, "Small"), { ...variant(8, "Large"), price: "8.00" }]), description: "Dishwasher safe" } as ShopProduct));
  expect(await screen.findByText("Saved.")).toBeVisible();
});

it("follows rows removed, added and archived while the save ran (screens-04 L3)", () => {
  const before = formFromProduct(product("Mug", [variant(7, "Small"), variant(9, "Old")]));
  const row = { ...before.variants[0], id: undefined, key: "new", name: "Large" };
  const sent = { ...before, variants: [...before.variants, row] };
  const answer = formFromProduct(product("Mug", [variant(7, "Small"), variant(9, "Old"), variant(12, "Large")]));
  const added = { ...row, key: "later", name: "Later" };
  const next = keepTypedProduct({ ...sent, variants: [{ ...sent.variants[0], sku: "S-1" }, added] }, sent, answer);
  expect(next.variants.map(({ id, name, sku }) => [id, name, sku])).toEqual([[7, "Small", "S-1"], [undefined, "Later", ""], [12, "Large", ""]]);
});
