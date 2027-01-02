import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { ProblemReportsQueue } from "./ProblemReportsQueue";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));

const space = { id: 7, name: "Forge", public_code: "forge", slug: "forge", telegram_group_chat_id: "", frontend_domain: null,
  hidden_from_central_directory: false };
const row = (id: number) => ({ id, requester_username: "ada", label: "Drill", note: `Note ${id}`, created_at: "2026-11-01T10:00:00Z", items: [] });

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("page=2")
    ? { count: 25, next: null, previous: "x", results: [row(25)] }
    : { count: 25, next: "x", previous: null, results: Array.from({ length: 24 }, (_, i) => row(i + 1)) }));
});

describe("ProblemReportsQueue paging", () => {
  it("reads the DRF envelope and fetches page 2 on demand", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ProblemReportsQueue makerspace={space} /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Note 1", { selector: "span" })).toBeInTheDocument();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/problem-reports");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Note 25", { selector: "span" })).toBeInTheDocument();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/problem-reports?page=2");
  });

  it("goes back to page 1 when its last page is gone, instead of an error with no way back (screens-06-r3 F1)", async () => {
    let gone = false;
    const answers = staffRequest.getMockImplementation() as (path: string) => Promise<unknown>;
    staffRequest.mockImplementation((path: string) => gone && path.includes("page=2")
      ? Promise.reject(new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" })) : answers(path));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><ProblemReportsQueue makerspace={space} /></MemoryRouter></QueryClientProvider>);
    await screen.findByText("Note 1", { selector: "span" });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Note 25", { selector: "span" });
    gone = true;
    await act(() => client.resetQueries());
    expect(await screen.findByText("Note 1", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();
  });
});
