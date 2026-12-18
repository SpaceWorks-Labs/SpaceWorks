import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { TicketOrderOptions } from "./TicketOrderOptions";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));
const request = vi.mocked(staffRequest);
const path = "/admin/events/7/ticket-types/";
const result = (id: number, name: string, count = 1) => ({ count, results: [{ id, name }] });
beforeEach(() => { request.mockReset(); });

function Address() {
  return <output aria-label="URL query">{useLocation().search}</output>;
}

function show(disabled = false, url = "/staff/events/7") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}>
    <TicketOrderOptions eventId={7} disabled={disabled} /><Address />
  </MemoryRouter></QueryClientProvider>);
  return client;
}

it.each([
  [503, "storage_unavailable", true],
  [403, "permission_denied", false],
])("distinguishes a list failure with status %s and code %s from an empty catalogue", async (status, code, retryable) => {
  request.mockRejectedValueOnce(new StructuredApiError(status, { detail: "Ticket types unavailable", code }))
    .mockResolvedValueOnce(result(1, "General admission"));
  const client = show();
  expect(screen.queryByText("Add a ticket type first.")).toBeNull();
  await screen.findByRole("alert");
  expect(client.getQueryState(["event", 7, "ticket-types", 1])?.error).toMatchObject({ status, code });
  expect(screen.queryByText("Add a ticket type first.")).toBeNull();
  if (retryable) {
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("form", { name: "Order options for General admission" })).toBeVisible();
  } else {
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  }
});

it("reaches ticket type 25 and stores the page in the URL", async () => {
  request.mockImplementation(async url => url.endsWith("?page=2") ? result(25, "Last ticket", 25) : result(1, "First ticket", 25));
  show();
  await screen.findByRole("form", { name: "Order options for First ticket" });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByRole("form", { name: "Order options for Last ticket" })).toBeVisible();
  expect(screen.getByLabelText("URL query")).toHaveTextContent("?ticket-options-page=2");
  expect(request).toHaveBeenCalledWith(path + "?page=2");
});

it("can return to page 1 after an invalid page number is refused", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" }))
    .mockResolvedValueOnce(result(1, "General admission"));
  show(false, "/staff/events/7?ticket-options-page=2");
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "Previous" }));
  expect(await screen.findByRole("form", { name: "Order options for General admission" })).toBeVisible();
  expect(screen.getByLabelText("URL query")).toBeEmptyDOMElement();
});

it("prevents duplicate submissions until the request settles and retains the draft on failure", async () => {
  const refusal = new StructuredApiError(409, { detail: "Ticket changed.", code: "stale_version" });
  request.mockImplementation(async (_url, init) => {
    if (init?.method === "PATCH") throw refusal;
    return result(1, "General admission");
  });
  const client = show();
  const form = await screen.findByRole("form", { name: "Order options for General admission" });
  fireEvent.change(screen.getByLabelText("Tier group"), { target: { value: "Evening" } });
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  expect(await screen.findByRole("alert")).toHaveTextContent("Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again.");
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 409, code: "stale_version" });
  expect(screen.getByLabelText("Tier group")).toHaveValue("Evening");
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(1);
  fireEvent.submit(form);
  await waitFor(() => expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(2));
});

it("keeps read-only options from submitting", async () => {
  request.mockResolvedValue(result(1, "General admission"));
  show(true);
  fireEvent.submit(await screen.findByRole("form", { name: "Order options for General admission" }));
  expect(screen.getByRole("button", { name: "Save options" })).toBeDisabled();
  expect(request.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(0);
});
