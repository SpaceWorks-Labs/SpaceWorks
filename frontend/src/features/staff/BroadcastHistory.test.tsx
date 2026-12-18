import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { BroadcastHistory } from "./BroadcastHistory";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn(),
}));

it("reads the original send count and can move to older announcements", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => ({
    count: 25, results: [{ id: 1, title: path.endsWith("page=2") ? "Older announcement" : "Room changed",
      body: "Meet in the annex.", recipients: 3, created_at: "2026-12-14T09:00:00Z" }],
  }));
  render(<QueryClientProvider client={new QueryClient()}><BroadcastHistory makerspaceId={9} /></QueryClientProvider>);
  expect(await screen.findByRole("heading", { name: "Room changed" })).toBeVisible();
  expect(screen.getByText("Queued for 3 eligible members")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(await screen.findByRole("heading", { name: "Older announcement" })).toBeVisible();
  expect(staffRequest).toHaveBeenLastCalledWith("/notifications/broadcasts/9/history?page=2");
});
