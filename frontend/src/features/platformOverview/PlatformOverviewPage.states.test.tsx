import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiError } from "../../lib/api/errors";
import { PlatformOverviewPage } from "./PlatformOverviewPage";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const READY = { status: "ready", window: { starts_at: "2026-11-01T00:00:00Z", ends_at: "2026-11-30T00:00:00Z" },
  computed_at: "2026-11-26T09:00:00Z", spaces: [], reports_space_ids: [], blocks: [], money: null, modules: [], excluded_count: 0 };

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PlatformOverviewPage /></QueryClientProvider>);
}

beforeEach(() => { staffRequest.mockReset(); });

describe("platform overview states (UX-D)", () => {
  it("draws the counting window in UTC days, whatever the browser's time zone", async () => {
    staffRequest.mockResolvedValue(READY);
    mount();
    // 2026-11-01T00:00Z is still 31 October west of UTC; the label says UTC days, so it must read 1 November.
    expect(await screen.findByText(/From Nov 1, 2026 to Nov 30, 2026 \(UTC days\)/)).toBeInTheDocument();
  });

  it("shows a failed Recompute with Retry instead of dropping it", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("refresh=true")) throw apiError(503, { detail: "The overview worker is not running." });
      return READY;
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Recompute" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't recompute the totals.");
    expect(alert).toHaveTextContent("The overview worker is not running.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(staffRequest.mock.calls.filter(([path]) => String(path).includes("refresh=true"))).toHaveLength(2);
  });

  it("shows a refused Recompute without Retry (a 403 answers the same again)", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("refresh=true")) throw apiError(403, { detail: "You do not have permission to perform this action." });
      return READY;
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Recompute" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't recompute the totals.");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });
});
