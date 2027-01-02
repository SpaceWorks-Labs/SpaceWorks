import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import type { FeedScope } from "../../../members/calendarFeeds/ownerScope";
import { MaintenanceFeedControl } from "./MaintenanceFeedControl";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest }));
vi.mock("../../../members/calendarFeeds/ownerScope", () => ({
  OwnerScoped: ({ children }: { children: (scope: FeedScope) => ReactNode }) => <>{children({ key: ["person", "owner"], admitted: () => true })}</>,
}));

it("reads the current calendar state, then confirms a rotation before issuing a replacement", async () => {
  const path = "/admin/makerspaces/7/maintenance/feed";
  staffRequest.mockImplementation(async (_path, init) => init?.method === "POST"
    ? { feed_url: "https://example.test/calendar", token_hint: "hint" } : { enabled: true });
  render(<QueryClientProvider client={new QueryClient()}><MaintenanceFeedControl makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Rotate calendar link" }));
  const dialog = await screen.findByRole("dialog", { name: "Rotate calendar link?" });
  expect(staffRequest).toHaveBeenCalledWith(path, {}, "person");
  expect(staffRequest.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  expect(within(dialog).getByText("Existing subscriptions will stop updating.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Rotate link" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(path, { method: "POST", body: "{}" }, "person"));
});
