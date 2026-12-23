import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { CountSection } from "./StocktakeCountSection";
import type { Makerspace } from "./shared";

const state = vi.hoisted(() => ({ blind: true, lines: [] as object[] }));
vi.mock("./shared", () => ({ useStaffGet: (_key: unknown, path: string) => ({
  data: !path ? undefined : path.includes("/assets") ? { results: [{ id: 2, asset_tag: "DRILL-2", status: "lost" }] } :
    path.includes("/inventory?") ? { results: [{ id: 1, name: "Drill", tracking_mode: "individual" }] } :
    path.includes("/containers?") ? { results: [] } : { id: 7, status: "counting", blind: state.blind, lines: state.lines },
  isLoading: false,
}) }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: () => null }));
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));

beforeEach(() => { state.blind = true; state.lines = []; });
// The product field is a type-to-find picker (persona-fx-lending F11), not a native select.
function pickProduct() {
  fireEvent.focus(screen.getByRole("combobox", { name: "Product for asset" }));
  fireEvent.mouseDown(screen.getByRole("option", { name: /Drill/ }));
}

it("hides stored asset condition in a blind count selector", () => {
  render(<QueryClientProvider client={new QueryClient()}>
    <CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  expect(screen.getByRole("option", { name: "DRILL-2" })).toBeInTheDocument();
  expect(screen.queryByRole("option", { name: "DRILL-2 (Lost)" })).not.toBeInTheDocument();
});

it("shows stored asset condition for a normal count", () => {
  state.blind = false;
  render(<QueryClientProvider client={new QueryClient()}>
    <CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Count type"), { target: { value: "asset" } });
  pickProduct();
  expect(screen.getByRole("option", { name: "DRILL-2 (Lost)" })).toBeInTheDocument();
});

it("keeps completed sessions read-only", () => {
 render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} readOnly /></QueryClientProvider>);
 expect(screen.queryByRole("button", { name: "Record count" })).not.toBeInTheDocument();
 expect(screen.queryByRole("button", { name: "Start scanning" })).not.toBeInTheDocument();
 expect(screen.getByRole("heading", { name: "Counted so far" })).toBeInTheDocument();
});

it("resolves one scan at a time and announces the result; a failed scan is an alert (UX-B 1.0.0)", async () => {
  let release: (value: unknown) => void = () => {};
  const spy = request.mockReset().mockImplementationOnce(() => new Promise(resolve => { release = resolve; }))
    .mockRejectedValueOnce(new Error("That label belongs to another space."));
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider>);
  const field = screen.getByLabelText("QR payload");
  fireEvent.change(field, { target: { value: "qr-1" } });
  fireEvent.submit(field.closest("form")!);
  fireEvent.change(field, { target: { value: "qr-2" } });
  fireEvent.submit(field.closest("form")!);
  expect(spy).toHaveBeenCalledTimes(1);
  release({ type: "asset", asset_id: 2, product_id: 1, asset_tag: "DRILL-2" });
  expect(await screen.findByText("Scanned DRILL-2")).toHaveAttribute("role", "status");
  fireEvent.change(field, { target: { value: "qr-3" } });
  fireEvent.submit(field.closest("form")!);
  await waitFor(() => expect(screen.getByText("That label belongs to another space.").closest('[role="alert"]')).not.toBeNull());
});

it("removes a wrong count line before the count is completed (persona-fx-lending F11)", async () => {
  state.lines = [{ id: 31, product: 1, asset: null, expected_quantity: 2, counted_quantity: 5, variance_quantity: 3, condition: "available", container: null, notes: "" }];
  request.mockReset().mockResolvedValue(undefined);
  render(<QueryClientProvider client={new QueryClient()}><CountSection makerspace={{ id: 1 } as Makerspace} stocktakeId={7} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Remove Drill" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/stocktakes/7/count-lines/31", { method: "DELETE" }));
});
