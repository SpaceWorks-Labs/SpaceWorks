import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, staffRequest } from "../../../lib/api";
import { VolunteerQueue } from "./VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const entry = { id: 2, member: 9, member_name: "Ada", minutes: 90, worked_on: "2026-11-08", description: "", source: "manual", status: "pending",
  reviewed_at: null, review_note: "", created_at: "2026-11-08T00:00:00Z" };
const wrap = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><VolunteerQueue makerspaceId={3} /></QueryClientProvider>);
const posts = () => vi.mocked(staffRequest).mock.calls.filter(([path, init]) => String(path).endsWith("/volunteer-hours") && init?.method === "POST");

function fillLog() {
  fireEvent.change(screen.getByLabelText("Member's account number"), { target: { value: "9" } });
  fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "30" } });
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-11-08" } });
}

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

it("P2-F2 a retried volunteer log reuses its operation key", async () => {
  let fail = true;
  vi.mocked(staffRequest).mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && String(path).endsWith("/volunteer-hours")) {
      if (fail) { fail = false; throw new StructuredApiError(503, { code: "unavailable", detail: "Try later." }); }
      return entry;
    }
    return { count: 0, next: null, previous: null, results: [] };
  });
  wrap();
  await screen.findByLabelText("Minutes");
  fillLog();
  fireEvent.click(screen.getByRole("button", { name: "Log hours" }));
  await screen.findByText(/Try later/);
  fireEvent.click(screen.getByRole("button", { name: "Log hours" }));
  await waitFor(() => expect(posts()).toHaveLength(2));
  const keys = posts().map(([, init]) => (init?.headers as Record<string, string>)["Idempotency-Key"]);
  expect(keys[0]).toEqual(expect.any(String));
  expect(keys[1]).toBe(keys[0]);
});

it("P2-F2 two submits in the same tick send one request", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string, init?: RequestInit) =>
    init?.method === "POST" && String(path).endsWith("/volunteer-hours") ? entry : { count: 0, next: null, previous: null, results: [] });
  wrap();
  await screen.findByLabelText("Minutes");
  fillLog();
  const form = screen.getByRole("form", { name: "Log hours for a member" });
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  await waitFor(() => expect(posts()).toHaveLength(1));
});

it("P2-F7 steps back to the previous page when the page after an approval is empty", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (String(path).includes("page=2")) return { count: 0, next: null, previous: "x", results: [] };
    return { count: 25, next: "x", previous: null, results: [entry] };  // a second page: more than 24
  });
  wrap();
  expect(await screen.findByText("Ada")).toBeVisible();
  fireEvent.click(within(screen.getByRole("region", { name: "Volunteer hours" })).getByRole("button", { name: "Next" }));
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([path]) => String(path).includes("page=2"))).toBe(true));
  await waitFor(() => expect(screen.getByText("Ada")).toBeVisible());
  expect(screen.queryByText("Nothing waiting for approval.")).toBeNull();
});

it("P2-F7 steps back from a 404 not_found page", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (String(path).includes("page=2")) throw new StructuredApiError(404, { code: "not_found", detail: "Invalid page." });
    return { count: 25, next: "x", previous: null, results: [entry] };  // a second page: more than 24
  });
  wrap();
  await screen.findByText("Ada");
  fireEvent.click(within(screen.getByRole("region", { name: "Volunteer hours" })).getByRole("button", { name: "Next" }));
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([path]) => String(path).includes("page=2"))).toBe(true));
  await waitFor(() => expect(screen.getByText("Ada")).toBeVisible());
  expect(screen.queryByText(/Invalid page/)).toBeNull();
});
