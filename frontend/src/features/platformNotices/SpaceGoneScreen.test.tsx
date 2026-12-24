import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PausedTenantGate } from "./PausedTenantGate";
// The real answers; `backend/tests/answer_contracts/test_small_answers.py` proves them.
import answers from "../../../../backend/tests/answer_contracts/fixtures/space-availability.json";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<object>(), publicV1Request }));

// UX-D (decision 1100): a closed (archived) or moved (tenant-migrated) space gets its own screen instead of
// the generic not-found, built to the availability contract `{ state }`.
async function gate(answer: Record<string, unknown>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  publicV1Request.mockResolvedValue(answer);
  await client.fetchQuery({ queryKey: ["tenant-bootstrap", "north-lab"], queryFn: () => Promise.reject(new StructuredApiError(404, { detail: "Not found." })) }).catch(() => undefined);
  render(<QueryClientProvider client={client}><MemoryRouter><PausedTenantGate slug="north-lab"><p>Not found page</p></PausedTenantGate></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(publicV1Request).toHaveBeenCalledWith("/public/makerspaces/north-lab/availability"));
}

beforeEach(() => { publicV1Request.mockReset(); });

describe("closed and moved spaces", () => {
  it("says an archived space has closed, with a way on", async () => {
    await gate(answers.archived);
    expect(await screen.findByRole("heading", { name: "This space has closed" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Find another space" })).toHaveAttribute("href", "/");
    expect(screen.queryByText("Not found page")).toBeNull();
  });

  it("tells a moved space's visitors to ask the space, and offers no address (api-contract F6)", async () => {
    await gate(answers.moved);
    expect(await screen.findByRole("heading", { name: "This space has moved" })).toBeInTheDocument();
    expect(screen.getByText("Contact the space for its new address.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Find another space" })).toHaveAttribute("href", "/");
    expect(screen.getAllByRole("link").filter(link => !["/", "#main-content"].includes(link.getAttribute("href") ?? ""))).toEqual([]);
  });
});
