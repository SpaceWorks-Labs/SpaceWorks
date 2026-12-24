import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { WarrantySection } from "./WarrantySection";

afterEach(() => { vi.unstubAllGlobals(); });

it("an item without a warranty shows the empty form, not an error", async () => {
  // DRF renders `Response(None)` as a 200 with an empty body (user-journeys F5).
  const fetcher = vi.fn(async () => new Response("", { status: 200, headers: { "X-Request-ID": "ref-1234" } }));
  vi.stubGlobal("fetch", fetcher);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><WarrantySection hostKind="asset" hostId={5} /></QueryClientProvider>);
  await waitFor(() => expect(client.getQueryState(["warranty", "asset", 5])?.status).toBe("success"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Save warranty details first to attach documents.")).toBeVisible();
});
