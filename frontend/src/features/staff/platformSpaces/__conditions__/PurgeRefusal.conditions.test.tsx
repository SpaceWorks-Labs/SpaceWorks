import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { PurgeDialog, unsettledLines } from "../PurgeDialog";
import type { HealthCard } from "../spacesApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const card = { id: 7, name: "North Lab", slug: "north-lab" } as HealthCard;
const open = (onClose = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><PurgeDialog card={card} onClose={onClose} /></QueryClientProvider>);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "north-lab" } });
  fireEvent.click(screen.getByRole("button", { name: "Purge for good" }));
  return onClose;
};

describe("purge refused for unsettled money (decision 1132a)", () => {
  beforeEach(() => vi.clearAllMocks());
  it("keeps the dialog open, says nothing was deleted and lists the amounts when the body carries them", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "purge_refused_unsettled_money", detail: "Unsettled money blocks the purge.",
      amounts: { pending_payments: { usd: "12.50" }, open_event_payouts_minor: { usd: 4000 } } }));
    const onClose = open();
    expect(await screen.findByRole("note")).toHaveTextContent(/Nothing was deleted/);
    expect(screen.getByText("Pending payments: 12.50 USD")).toBeInTheDocument();
    expect(screen.getByText(/Open event payouts: .*40/)).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
  it("still says nothing was deleted for the route's re-wrapped lifecycle_refused", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "lifecycle_refused", detail: "Unsettled money blocks the purge (pending: 12 USD)." }));
    open();
    expect(await screen.findByRole("note")).toHaveTextContent(/Nothing was deleted/);
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });
  it("reads no lines from a missing or malformed amounts body", () => {
    expect(unsettledLines(undefined)).toEqual([]);
    expect(unsettledLines("x")).toEqual([]);
  });
});
