import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { StaffScreenPrivacy } from "./StaffScreenPrivacy";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn(),
}));

it("updates the signed-in staff member’s display privacy in the selected space", async () => {
  vi.mocked(staffRequest).mockResolvedValueOnce({ hidden_from_screens: false }).mockResolvedValueOnce({ hidden_from_screens: true });
  render(<QueryClientProvider client={new QueryClient()}>
    <StaffScreenPrivacy accountId={12} makerspaceId={7} slug="annex" />
  </QueryClientProvider>);
  const checkbox = await screen.findByRole("checkbox", { name: "Hide me from screens" });
  expect(checkbox).not.toBeChecked();
  fireEvent.click(checkbox);
  expect(await screen.findByText("Screen privacy saved.")).toBeVisible();
  expect(checkbox).toBeChecked();
  expect(staffRequest).toHaveBeenLastCalledWith("/admin/makerspace/7/presence-sessions/my-screen-privacy",
    { method: "PATCH", body: JSON.stringify({ hidden_from_screens: true }) });
});
