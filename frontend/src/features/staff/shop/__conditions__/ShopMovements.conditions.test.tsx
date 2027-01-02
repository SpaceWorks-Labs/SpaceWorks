import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatDateTime } from "../../../../lib/format";
import { StructuredApiError } from "../../../../lib/api/errors";
import { ShopMovements } from "../ShopMovements";

// Lane UX-C (decisions 1089/1090), journey J16 "shop (staff)": a variant's stock history under the server-answer
// states, kinds in words (with and without an order, and an unknown kind), signed quantities, the shared date
// format, the "showing the latest" line past one page, and closing.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const move = (over: object = {}) => ({ id: 1, kind: "sale", quantity: -2, balance_after: 8, order: 41, actor_name: "Dana Desk", reason: "",
  created_at: "2026-11-20T10:00:00Z", ...over });
const page = (results: unknown[], count = results.length) => ({ count, next: null, previous: null, results });
function show(onClose = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ShopMovements makerspaceId={2} variantId={7} label="Sticker pack" onClose={onClose} /></QueryClientProvider>);
  return onClose;
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("stock history", () => {
  it("reads each change in words with signed quantities and the shared date format", async () => {
    api.staffRequest.mockResolvedValue(page([move(), move({ id: 2, kind: "restock", quantity: 10, order: null, reason: "Supplier delivery" }),
      move({ id: 3, kind: "cycle_adjust", quantity: 1, order: null })]));
    show();
    expect(await screen.findByText("Sold · order #41")).toBeInTheDocument();
    expect(screen.getByText("Restocked")).toBeInTheDocument();
    expect(screen.getByText("cycle adjust")).toBeInTheDocument();
    expect(screen.getByText("+10")).toBeInTheDocument();
    expect(screen.getByText("-2")).toBeInTheDocument();
    expect(screen.getByText("Supplier delivery")).toBeInTheDocument();
    expect(screen.getAllByText(formatDateTime("2026-11-20T10:00:00Z")).length).toBe(3);
  });

  it("says how many it shows when the server has more than one page", async () => {
    api.staffRequest.mockResolvedValue(page([move()], 60));
    show();
    expect(await screen.findByText("Showing the latest 1 of 60 changes.")).toBeInTheDocument();
  });

  it("shows the empty line", async () => {
    api.staffRequest.mockResolvedValue(page([]));
    show();
    expect(await screen.findByText("No stock changes yet.")).toBeInTheDocument();
  });

  it.each([
    [new StructuredApiError(403, { detail: "Your role does not include the shop." })],
    [new StructuredApiError(503, { detail: "The shop is unavailable." })],
  ])("explains a failed load (%s)", async (error) => {
    api.staffRequest.mockRejectedValue(error);
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent(error.detail!);
  });

  it("closes from its footer", async () => {
    api.staffRequest.mockResolvedValue(page([]));
    const onClose = show();
    const closes = await screen.findAllByRole("button", { name: /^Close/ });
    fireEvent.click(closes[closes.length - 1]);
    expect(onClose).toHaveBeenCalled();
  });
});
