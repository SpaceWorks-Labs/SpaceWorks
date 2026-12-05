import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OverviewModulesSection } from "./OverviewModulesSection";
import { OverviewMoneySection } from "./OverviewMoneySection";
import type { OverviewDrillSpace } from "./overviewFormat";
import { downloadOverviewCsv, isComputing, readyOverview, type OverviewQuery } from "./platformOverviewApi";

const api = vi.hoisted(() => ({ staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequestBlob: api.staffRequestBlob }));

const space = (id: number, name: string, extra: Partial<OverviewDrillSpace> = {}): OverviewDrillSpace =>
  ({ id, name, slug: name.toLowerCase(), excluded_reason: null, directory_hidden: false, reportsEnabled: true, ...extra });
const spaces = new Map([1, 2, 3, 4, 5, 6, 7].map(id => [id, space(id, `Space ${id}`)]));

describe("OverviewModulesSection", () => {
  const data = (over: object) => ({ hidden_blocks: [], modules: [], ...over }) as never;

  it("lists the first five spaces with a module on and counts the rest", () => {
    render(<OverviewModulesSection spaces={spaces} data={data({ modules: [
      { key: "events", label: "Events", on_in: 7, off_in: 0, space_ids: [1, 2, 3, 4, 5, 6, 7] },
      { key: "shop", label: "Shop", on_in: 0, off_in: 7, space_ids: [] },
    ] })} />);
    expect(screen.getByText("Space 1, Space 2, Space 3, Space 4, Space 5 and 2 more")).toBeVisible();
    expect(screen.getByText("None")).toBeVisible();
  });

  it("falls back to the id for a space the overview did not list", () => {
    render(<OverviewModulesSection spaces={new Map()} data={data({ modules: [{ key: "events", label: "Events", on_in: 1, off_in: 0, space_ids: [42] }] })} />);
    expect(screen.getByText("#42")).toBeVisible();
  });

  it("names sections hidden because their module is off everywhere, singular and plural", () => {
    render(<OverviewModulesSection spaces={spaces} data={data({ hidden_blocks: [
      { key: "machines", label: "Machines", off_in: 1 }, { key: "events", label: "Events", off_in: 4 }] })} />);
    const list = screen.getByRole("list", { name: "Sections with their module off in every space" });
    expect(within(list).getByText(/Machines/).closest("li")).toHaveTextContent("is hidden: its module is off in the only space.");
    expect(within(list).getByText(/Events/).closest("li")).toHaveTextContent("is hidden: its module is off in all 4 spaces.");
  });
});

describe("OverviewMoneySection", () => {
  const metrics = [{ key: "paid", label: "Paid" }, { key: "charges", label: "Charges" }];
  const money = (currencies: unknown[]) => ({ off_in: 0, metrics, currencies }) as never;

  it("shows each currency on its own with a total that only adds that currency", () => {
    render(<OverviewMoneySection spaces={spaces} money={money([
      { currency: "usd", totals: { charges: 3, amounts: { paid: "30.00" } }, rows: [
        { makerspace_id: 1, charges: 1, amounts: { paid: "10.00" } }, { makerspace_id: 2, charges: 2, amounts: { paid: "20.00" } }] },
      { currency: "inr", totals: { charges: 1, amounts: { paid: "500.00" } }, rows: [{ makerspace_id: 3, charges: 1, amounts: { paid: "500.00" } }] },
    ])} />);
    expect(screen.getByRole("heading", { name: "USD" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "INR" })).toBeVisible();
    expect(screen.getByText("On in every space.", { exact: false })).toBeVisible();
    expect(screen.getAllByText(/\$30\.00/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/\$530/)).toBeNull();
  });

  it("says so when no money moved in the period", () => {
    render(<OverviewMoneySection spaces={spaces} money={money([])} />);
    expect(screen.getByText("No money was recorded in this period.")).toBeVisible();
  });
});

describe("overview helpers", () => {
  const query: OverviewQuery = { preset: "this_year", start: "", end: "", includeExcluded: false };
  let click = vi.fn<() => void>();

  beforeEach(() => {
    api.staffRequestBlob.mockReset();
    click = vi.fn<() => void>();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(click);
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() });
  });
  afterEach(() => { vi.restoreAllMocks(); });

  it("tells a computing answer from a ready one", () => {
    const computing = { status: "computing", retry_after_seconds: 3 } as never;
    const ready = { status: "ready" } as never;
    expect(isComputing(computing)).toBe(true);
    expect(isComputing(ready)).toBe(false);
    expect(readyOverview(computing)).toBeUndefined();
    expect(readyOverview(ready)).toBe(ready);
    expect(readyOverview(undefined)).toBeUndefined();
  });

  it("downloads the CSV, and reports false while the server is still computing", async () => {
    api.staffRequestBlob.mockResolvedValueOnce(new Blob(["a,b"], { type: "text/csv" }));
    await expect(downloadOverviewCsv(query)).resolves.toBe(true);
    expect(click).toHaveBeenCalledTimes(1);
    expect(api.staffRequestBlob).toHaveBeenCalledWith("/admin/platform/overview/export?period=this_year", { cache: "no-store" });
    api.staffRequestBlob.mockResolvedValueOnce(new Blob(["{}"], { type: "application/json" }));
    await expect(downloadOverviewCsv(query)).resolves.toBe(false);
    expect(click).toHaveBeenCalledTimes(1);
  });
});
