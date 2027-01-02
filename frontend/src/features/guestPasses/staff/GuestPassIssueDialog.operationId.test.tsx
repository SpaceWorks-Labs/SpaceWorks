import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { GuestPassIssueDialog } from "./GuestPassIssueDialog";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

// screens-07 F17: one id for the dialog's whole life made a corrected request look like a replay of the first.
it("keeps the id for an identical retry and takes a new one for a corrected request", async () => {
  vi.mocked(staffRequest).mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable", detail: "Down" }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <GuestPassIssueDialog makerspaceId={3} mode="issue" onClose={vi.fn()} /></QueryClientProvider>);
  const ids = () => vi.mocked(staffRequest).mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(String(init!.body)).operation_id);
  const send = async (count: number) => {
    await waitFor(() => expect(screen.getByRole("button", { name: "Issue pass" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Issue pass" }));
    await waitFor(() => expect(ids()).toHaveLength(count));
  };
  fireEvent.change(screen.getByLabelText("Guest's e-mail or account number"), { target: { value: "guest@example.org" } });
  await send(1);
  await send(2);
  await waitFor(() => expect(screen.getByLabelText("Day")).toBeEnabled());
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2030-01-02" } });
  await send(3);
  expect(ids()[1]).toBe(ids()[0]);
  expect(ids()[2]).not.toBe(ids()[0]);
});
