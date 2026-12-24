import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { apiError } from "../../lib/api/errors";
import { PlatformInsightsPage } from "./PlatformInsightsPage";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

it("a failed background refresh keeps the figures and says so (screens-06 F10)", async () => {
  staffRequest.mockResolvedValueOnce({ window: { starts_at: "2026-11-01T00:00:00Z", ends_at: "2026-11-30T00:00:00Z" }, growth: [], outbox: [],
    staff_mfa: { active: 41, enabled: 30, without_mfa: 11, adoption_percent: 73 } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><PlatformInsightsPage /></QueryClientProvider>);
  expect(await screen.findByText("41")).toBeInTheDocument();
  staffRequest.mockRejectedValue(apiError(503, { detail: "Down" }));
  await act(async () => { await client.invalidateQueries(); });
  expect(await screen.findByText("Couldn't refresh.")).toBeInTheDocument();
  expect(screen.getByText("41")).toBeInTheDocument();
});
