import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { PersonDataRequests } from "./PersonDataRequests";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const job = { id: "j1", status: "available", created_at: "2026-03-03T10:00:00Z", expires_at: "2999-01-01T00:00:00Z" };
const show = (state: object) => {
  api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) =>
    path.endsWith("/download") ? { url: "https://files.example.test/one.zip", expires_at: "2999-01-01T00:00:00Z" } : init?.method ? {} : state);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PersonDataRequests makerspaceId={4} userId={21} /></QueryClientProvider>);
};
beforeEach(() => { api.staffRequest.mockReset(); });

it("says why a file staff asked for was not made (persona-fx-setup-r3 F5)", async () => {
  show({ can_download: false, can_record_erasure: false, latest: { ...job, status: "failed", failure_code: "quota_exceeded" } });
  expect(await screen.findByText("This space reached its data export limit, so no file was made.")).toBeVisible();
});

it("says that the person is told of a recorded erasure request at once (persona-fx-setup-r3 F4)", async () => {
  show({ can_download: false, can_record_erasure: true, latest: null });
  fireEvent.click(await screen.findByRole("button", { name: "Record an erasure request" }));
  expect(await screen.findByText(/This person is told now, so they can withdraw a request they did not make/)).toBeVisible();
});

it("says that the requests of a person could not be loaded, and stays silent on a refusal", async () => {
  const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PersonDataRequests makerspaceId={4} userId={21} /></QueryClientProvider>);
  api.staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Service unavailable" }));
  const page = mount();
  expect(await screen.findByText(/Couldn't load this person's data requests/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  page.unmount();
  api.staffRequest.mockReset().mockRejectedValue(new StructuredApiError(403, { detail: "No." }));
  const refused = mount();
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
  expect(refused.container).toBeEmptyDOMElement();
});
