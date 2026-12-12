import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { ShelfChecksPanel } from "./ShelfChecksPanel";
import { ShowOnShelf } from "./ShowOnShelf";
import { StocktakeShelfGuide } from "./StocktakeShelfGuide";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const calls = (needle: string) => staffRequest.mock.calls.filter(([path]) => String(path).includes(needle));
const refuse = (detail: string, status = 400) => new StructuredApiError(status, { detail });

beforeEach(() => { staffRequest.mockReset(); });

describe("ShowOnShelf refusals", () => {
  it("covered target: a refused pointer shows an alert and the buttons stay usable", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (path.includes("/shelf-pointer/show")) throw refuse("The pointer is offline."); return { results: [{ covered: true }] }; });
    wrap(<ShowOnShelf makerspaceId={1} targetType="item" targetId={5} />);
    fireEvent.click(await screen.findByRole("button", { name: "Show on shelf" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("Pointer sent.")).toBeNull();
    expect(screen.getByRole("button", { name: "Show on shelf" })).toBeEnabled();
  });

  it("list that already knows coverage makes no coverage request", async () => {
    staffRequest.mockResolvedValue({});
    wrap(<ShowOnShelf makerspaceId={1} targetType="storage_location" targetId="Shelf A" covered />);
    expect(screen.getByRole("button", { name: "Show on shelf" })).toBeInTheDocument();
    expect(calls("coverage")).toHaveLength(0);
  });
});

describe("ShelfChecksPanel states", () => {
  const rows = [{ location: "Shelf A", item_count: 2, covered: false }];

  it("no marks yet: Save is disabled and no check is sent", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("/locations") ? rows : { count: 0, next: null, previous: null, results: [] });
    wrap(<ShelfChecksPanel makerspaceId={1} />);
    await screen.findByText("Shelf A");
    expect(screen.getByRole("button", { name: /Save shelf check/ })).toBeDisabled();
  });

  it("a refused save keeps the marks so the walk is not lost", async () => {
    staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
      if (path.includes("/locations")) return rows;
      if (init?.method === "POST") throw refuse("Shelf checks are off.");
      return { count: 0, next: null, previous: null, results: [] };
    });
    wrap(<ShelfChecksPanel makerspaceId={1} />);
    await screen.findByText("Shelf A");
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    fireEvent.click(screen.getByRole("button", { name: /Save shelf check/ }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "OK" })).toHaveAttribute("aria-pressed", "true");
  });

  it("a saved walk clears the marks and says so", async () => {
    staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
      if (path.includes("/locations")) return rows;
      if (init?.method === "POST") return { id: "c1" };
      return { count: 0, next: null, previous: null, results: [] };
    });
    wrap(<ShelfChecksPanel makerspaceId={1} />);
    await screen.findByText("Shelf A");
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    fireEvent.click(screen.getByRole("button", { name: /Save shelf check/ }));
    expect(await screen.findByText("Shelf check saved.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "OK" })).toHaveAttribute("aria-pressed", "false");
  });

  it("no storage locations match: explains instead of offering a save", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("/locations") ? [] : { count: 0, next: null, previous: null, results: [] });
    wrap(<ShelfChecksPanel makerspaceId={1} />);
    expect(await screen.findByText(/No storage locations match/)).toBeInTheDocument();
  });
});

describe("StocktakeShelfGuide controls", () => {
  const products = [{ id: 1, name: "Resistors", storage_location: "Shelf A" }, { id: 2, name: "Bolts", storage_location: "Shelf B" }];
  const respond = () => staffRequest.mockImplementation(async (path: string) => path.includes("/locations") ? [{ location: "Shelf A", item_count: 1, covered: true }, { location: "Shelf B", item_count: 1, covered: true }] : { sent: 1 });

  it("skipping a shelf moves to the next one without pointing at the skipped shelf again", async () => {
    respond();
    wrap(<StocktakeShelfGuide makerspaceId={1} products={products} counted={new Set()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Guide with the pointer" }));
    await screen.findByText("Shelf A");
    fireEvent.click(screen.getByRole("button", { name: "Skip this shelf" }));
    await screen.findByText("Shelf B");
    await waitFor(() => expect(calls("/shelf-pointer/show")).toHaveLength(2));
  });

  it("every shelf counted: says so, and Finish clears the pointer", async () => {
    respond();
    wrap(<StocktakeShelfGuide makerspaceId={1} products={products} counted={new Set([1, 2])} />);
    fireEvent.click(await screen.findByRole("button", { name: "Guide with the pointer" }));
    expect(await screen.findByText("Every shelf has been counted or skipped.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Finish" }));
    await waitFor(() => expect(calls("/shelf-pointer/clear")).toHaveLength(1));
  });

  it("a refused pointer shows an alert while guiding", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (path.includes("/shelf-pointer/show")) throw refuse("Pointer offline."); return [{ location: "Shelf A", item_count: 1, covered: true }]; });
    wrap(<StocktakeShelfGuide makerspaceId={1} products={products.slice(0, 1)} counted={new Set()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Guide with the pointer" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
