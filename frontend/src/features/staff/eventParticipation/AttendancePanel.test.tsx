import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { AttendancePanel } from "./AttendancePanel";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const summary = { asked: 3, yes: 1, no: 0, pending: 2, released: 0, left_to_staff: 0, next_send_at: null };
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <AttendancePanel eventId={3} canConfigure={false} /></QueryClientProvider>);
const posts = () => request.mock.calls.filter(([, init]) => init?.method === "POST");
beforeEach(() => { request.mockReset(); });

it("asks before it emails everyone (screens-03 F16)", async () => {
  request.mockImplementation(async path => String(path).endsWith("/attendance-confirmation/") ? summary : { attendance_free_on_no: false });
  show();
  await waitFor(() => expect(screen.getByRole("button", { name: "Remind people who have not answered" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Remind people who have not answered" }));
  expect(screen.getByText(/2 people who have not answered get another email/)).toBeVisible();
  expect(posts()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Send the reminder" }));
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(JSON.parse(String(posts()[0][1]?.body))).toMatchObject({ kind: "reminder" });
});

it("a failed load shows the error with Retry, not a loader for ever (screens-03 F27)", async () => {
  request.mockRejectedValue(new StructuredApiError(500, { detail: "Replies could not be read." }));
  show();
  expect(await screen.findByText("Replies could not be read.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  expect(screen.queryByText("Loading replies…")).toBeNull();
});
