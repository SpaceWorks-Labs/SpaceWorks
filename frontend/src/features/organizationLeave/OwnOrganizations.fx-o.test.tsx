import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { OwnOrganizations } from "./OwnOrganizations";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: request }));

it("keeps the leave confirmation after the organization card is removed", async () => {
  let left = false;
  request.mockImplementation(async (path, init) => {
    if (init?.method === "POST") { left = true; return { state: "left", organization_id: 7 }; }
    if (path.startsWith("/member/organizations/")) return { next: null, count: left ? 0 : 1,
      results: left ? [] : [{ id: 7, name: "Robotics Club", leave_state: { membership_version: 2, allowed_actions: ["leave"] } }] };
    return [];
  });
  render(<QueryClientProvider client={new QueryClient()}><OwnOrganizations /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("checkbox", { name: /organization access will end/ }));
  fireEvent.click(screen.getByRole("button", { name: "Leave organization" }));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Leave Robotics Club" })).toBeNull());
  expect(screen.getByRole("status")).toHaveTextContent("You have left Robotics Club.");
});
