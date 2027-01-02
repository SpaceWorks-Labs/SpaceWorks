import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { memberRequest, StructuredApiError } from "../../lib/api";
import { RestrictedPayments } from "./RestrictedPayments";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));
vi.mock("./MemberPayments", () => ({ MemberPaymentRows: () => <p>Own charges</p> }));
beforeEach(() => vi.mocked(memberRequest).mockReset());
function show(id = 7) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <MemoryRouter><RestrictedPayments makerspaceId={id} name={"Very long makerspace name ".repeat(20)} /></MemoryRouter>
  </QueryClientProvider>);
  return client;
}

it("shows loading followed by an empty money state", async () => {
  let done!: (rows: []) => void;
  vi.mocked(memberRequest).mockReturnValue(new Promise(resolve => { done = resolve; }));
  show();
  expect(screen.getByRole("status", { name: "Loading payments..." })).toBeVisible();
  done([]);
  expect(await screen.findByText("Nothing to pay. You are all settled.")).toBeVisible();
});

// Decision 588: Retry only where a retry can succeed (5xx, 429, no response); a refusal is explained without it.
it.each([
  [403, "permission_denied", "Charges unavailable", "Charges unavailable"],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("shows %i %s without cached charges and without Retry", async (status, code, detail, message) => {
  vi.mocked(memberRequest).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const client = show();
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(client.getQueryState(["member", "restricted-payments", 7, 7, 1])?.error).toMatchObject({ status, code });
  expect(screen.queryByText("Own charges")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it.each([503])("shows a retryable %i failure without cached charges", async status => {
  vi.mocked(memberRequest).mockRejectedValueOnce(new StructuredApiError(status, { code: "service_unavailable", detail: "Charges unavailable" }))
    .mockResolvedValue([{ id: 1 }]);
  const client = show();
  expect(await screen.findByRole("alert")).toHaveTextContent("Charges unavailable");
  expect(client.getQueryState(["member", "restricted-payments", 7, 7, 1])?.error).toMatchObject({ status, code: "service_unavailable" });
  expect(screen.queryByText("Own charges")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Own charges")).toBeVisible();
});

it("does not request another space when tenant bootstrap failed", async () => {
  show(-1);
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load your makerspace. Try again.");
  expect(memberRequest).not.toHaveBeenCalled();
});
