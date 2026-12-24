import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CardJobList, type CardJob } from "./cardJobs";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));

const job = (id: number, error_code: string): CardJob => ({ id, kind: "zip", scope: "member_cards", scope_id: 0, state: "failed",
  total: 2, done: 0, failed: 0, progress: 0, error_code, download_ready: false, result_expires_at: null,
  created_at: "2026-11-01T00:00:00Z", started_at: null, finished_at: null });

describe("failed card jobs (backend-B17 r2 F8)", () => {
  it("says what to do, and offers trying again only where that can work", async () => {
    request.mockResolvedValue([job(1, "result_too_large"), job(2, "nothing_rendered"), job(3, "chunk_failed")]);
    render(<QueryClientProvider client={new QueryClient()}><CardJobList listPath="/x" /></QueryClientProvider>);
    expect(await screen.findByText(/Choose fewer cards/)).toBeInTheDocument();
    expect(screen.getByText(/No card could be made/)).toBeInTheDocument();
    expect(screen.getAllByText(/Try again/)).toHaveLength(1);
  });
});
