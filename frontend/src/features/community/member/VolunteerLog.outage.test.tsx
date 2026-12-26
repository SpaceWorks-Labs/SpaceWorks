import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { memberRequest, StructuredApiError } from "../../../lib/api";
import { communityKeys } from "../api";
import { VolunteerLog } from "./VolunteerLog";

vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));
it("retries failed credits without refetching successfully loaded hours", async () => {
  const failure = new StructuredApiError(503, { code: "service_unavailable", detail: "Credits unavailable" });
  vi.mocked(memberRequest).mockReset().mockImplementation(async path => {
    if (path.endsWith("/volunteer-credits")) throw failure;
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><VolunteerLog makerspaceId={3} /></QueryClientProvider>);
  expect(await screen.findByText("No hours logged yet.")).toBeVisible();
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  await waitFor(() => expect(vi.mocked(memberRequest).mock.calls.filter(([path]) => path.endsWith("/volunteer-credits"))).toHaveLength(2));
  expect(vi.mocked(memberRequest).mock.calls.filter(([path]) => path.endsWith("/volunteer-hours"))).toHaveLength(1);
  const error = client.getQueryState(communityKeys.myCredits(3))!.error as StructuredApiError;
  expect({ status: error.status, code: error.code }).toEqual({ status: 503, code: "service_unavailable" });
});

it("refuses part or emptied minutes at the box and sends exactly the whole minutes typed (line-web-04b-r5)", async () => {
  vi.mocked(memberRequest).mockReset().mockImplementation(async (_path, init) => init?.method === "POST" ? { id: 1 } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><VolunteerLog makerspaceId={3} /></QueryClientProvider>);
  const minutes = await screen.findByRole("spinbutton", { name: "Minutes" });
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-20" } });
  const send = screen.getByRole("button", { name: "Send for approval" });
  fireEvent.change(minutes, { target: { value: "1.5" } });
  expect(screen.getByText("Enter a whole number.")).toBeVisible();
  expect(send).toBeDisabled();
  fireEvent.change(minutes, { target: { value: "" } });
  expect(screen.getByText("Enter a number.")).toBeVisible();
  fireEvent.submit(minutes.closest("form")!);
  expect(vi.mocked(memberRequest).mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  fireEvent.change(minutes, { target: { value: "45" } });
  fireEvent.click(send);
  await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalledWith("/member/makerspaces/3/volunteer-hours", expect.objectContaining({ method: "POST" })));
  const post = vi.mocked(memberRequest).mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(String(post[1]!.body))).toEqual({ minutes: 45, worked_on: "2026-12-20", description: "" });
});
