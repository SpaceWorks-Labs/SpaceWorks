import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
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

  it("names the old period while a new one loads, and drops its figures when that fails (screens-06 F10)", async () => {
    let fail!: (error: unknown) => void;
    staffRequest.mockImplementation((path: string) => path.includes("this_year") ? new Promise((_resolve, reject) => { fail = reject; }) : Promise.resolve(READY));
    mount();
    await screen.findByText(/From Nov 1, 2026/);
    fireEvent.click(screen.getByRole("radio", { name: "This year" }));
    expect(await screen.findByText(/figures below are still for the earlier choice\. From Nov 1, 2026/)).toBeInTheDocument();
    fail(apiError(503, { detail: "Down for now." }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Down for now.");
    expect(screen.queryByText(/From Nov 1, 2026/)).toBeNull();
    expect(screen.queryByText("Spaces counted")).toBeNull();
  });

  it("keeps the figures and says so when a refresh of the same period fails", async () => {
    staffRequest.mockResolvedValueOnce(READY);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><PlatformOverviewPage /></QueryClientProvider>);
    await screen.findByText(/From Nov 1, 2026/);
    staffRequest.mockRejectedValue(apiError(503, { detail: "Down" }));
    await act(async () => { await client.invalidateQueries(); });
    expect(await screen.findByText("Couldn't refresh.")).toBeInTheDocument();
    expect(screen.getByText("Spaces counted")).toBeInTheDocument();
  });
});
