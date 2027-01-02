import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { SeriesInvitesPanel } from "./SeriesInvitesPanel";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));

it("keeps what was not an address so it can be corrected, and sends the end on the series clock (screens-03 F32, F17)", async () => {
  const request = vi.mocked(staffRequest);
  request.mockImplementation(async (_path, init) => init?.method === "POST" ? { created: [{ id: 1 }], skipped: 0 } : { count: 0, next: null, previous: null, results: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SeriesInvitesPanel seriesId={5} timeZone="Asia/Kolkata" /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Email addresses"), { target: { value: "asha@example.com, ravi@example" } });
  fireEvent.change(screen.getByLabelText("Invitation ends (optional)"), { target: { value: "2026-12-20T18:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Add to the list" }));
  expect(await screen.findByText("1 address added.")).toBeVisible();
  await waitFor(() => expect(screen.getByLabelText("Email addresses")).toHaveValue("ravi@example"));
  const post = request.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(String(post[1]?.body))).toEqual({ emails: ["asha@example.com"], expires_at: "2026-12-20T12:30:00.000Z" });
});
