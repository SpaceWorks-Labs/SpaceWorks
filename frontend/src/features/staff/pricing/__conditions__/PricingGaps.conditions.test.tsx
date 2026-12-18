import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { DiscountEditor } from "../DiscountEditor";
import { priceOverrideKey, sourceWords, useSavePriceOverride } from "../priceOverrideApi";

// Decisions 1121-1123: a member discount rule and an item's price override, in each state, refusals in words.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const never = () => new Promise(() => undefined);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("a member discount rule (DiscountEditor)", () => {
  const show = (onDone = vi.fn()) => {
    const queries = client();
    const spy = vi.spyOn(queries, "invalidateQueries");
    render(<QueryClientProvider client={queries}><DiscountEditor makerspaceId={7} rule={null} currency="usd" domains={["loans"]} membershipOn={false} onDone={onDone} /></QueryClientProvider>);
    return { spy, onDone };
  };
  it("an empty form puts each problem on its own field and sends nothing", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    expect(screen.getByText("Give the discount a name.")).toBeVisible();
    expect(screen.getByText("Enter a percentage above 0 and up to 100.")).toBeVisible();
    expect(writes()).toHaveLength(0);
  });
  it("typing in a field clears only its own problem", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Student rate" } });
    expect(screen.queryByText("Give the discount a name.")).toBeNull();
    expect(screen.getByText("Enter a percentage above 0 and up to 100.")).toBeVisible();
  });
  it("an end before the start is refused on the end field", () => {
    show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Promo" } });
    fireEvent.change(screen.getByLabelText("Percent off (%)"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Starts (optional)"), { target: { value: "2026-12-10T10:00" } });
    fireEvent.change(screen.getByLabelText("Ends (optional)"), { target: { value: "2026-12-01T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    expect(screen.getByText("The end must be after the start.")).toBeVisible();
    expect(writes()).toHaveLength(0);
  });
  it("a valid rule is sent once, the discount list is refreshed, and the editor closes", async () => {
    const { spy, onDone } = show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Student rate" } });
    fireEvent.change(screen.getByLabelText("Percent off (%)"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(writes()).toHaveLength(1);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["pricing-discounts", 7] });
  });
  it("a refused rule shows the plain sentence and keeps every typed value", async () => {
    staffRequest.mockRejectedValue(apiError(400, { code: "discount_invalid", detail: "Percent and amount cannot both be set." }));
    show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Student rate" } });
    fireEvent.change(screen.getByLabelText("Percent off (%)"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The discount is not valid. Percent and amount cannot both be set.");
    expect(screen.getByLabelText("Name")).toHaveValue("Student rate");
  });
  it("the audience choices read in the app language, not as fixed English", () => {
    show();
    expect(screen.getByText("All members")).toBeVisible();
    expect(screen.getByText("One member")).toBeVisible();
  });
  it("saving is guarded while in flight", async () => {
    staffRequest.mockReturnValue(never());
    show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Student rate" } });
    fireEvent.change(screen.getByLabelText("Percent off (%)"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Create discount" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: /Saving|Create discount/ }));
    expect(writes()).toHaveLength(1);
  });
});

describe("an item's price override (useSavePriceOverride)", () => {
  const card = { components: [], target_type: "inventory_product", target_id: 4 };
  it("a saved override replaces the cached card and refreshes the item's own screens", async () => {
    staffRequest.mockResolvedValue(card);
    const queries = client();
    const spy = vi.spyOn(queries, "invalidateQueries");
    const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
    const hook = renderHook(() => useSavePriceOverride(7, "inventory_product", 4), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ components: [] } as never); });
    expect(queries.getQueryData(priceOverrideKey(7, "inventory_product", 4))).toEqual(card);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["inventory", 7] });
    expect(String(staffRequest.mock.calls[0][0])).toBe("/admin/makerspace/7/pricing/overrides/inventory_product/4");
  });
  it("a refused override leaves the cache alone and exposes the error to the screen", async () => {
    staffRequest.mockRejectedValue(apiError(403, { code: "setting_locked", detail: "Locked." }));
    const queries = client();
    const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
    const hook = renderHook(() => useSavePriceOverride(7, "bookable_space", 9), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ components: [] } as never).catch(() => undefined); });
    expect(queries.getQueryData(priceOverrideKey(7, "bookable_space", 9))).toBeUndefined();
    await waitFor(() => expect(hook.result.current.isError).toBe(true));
  });
  it("an unknown price source falls back to words, not a raw code", () => {
    expect(sourceWords("override")).toBe("this item's price");
    expect(sourceWords("something_new")).toBe("not priced");
  });
});
