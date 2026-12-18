import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { PlanAssignDialog } from "./PlanAssignDialog";
import type { HealthCard } from "./spacesApi";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));

it("distinguishes an unreadable assignment from a space with no plan", async () => {
  const error = new StructuredApiError(503, { code: "storage_unavailable" });
  let unavailable = true;
  vi.mocked(staffRequest).mockImplementation(async path => {
    if (path === "/admin/platform/hosting-plans") return [{ id: 9, name: "Standard", is_active: true }];
    if (unavailable) throw error;
    return null;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <PlanAssignDialog card={{ id: 7, name: "Workshop" } as HealthCard} onClose={vi.fn()} />
  </QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the current plan. Try again.");
  expect(client.getQueryState(["platform-space-plan", 7])?.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(screen.queryByText("No plan assigned: the fair-use defaults apply.")).toBeNull();
  expect(screen.getByRole("combobox", { name: "Plan" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Save plan" })).toBeDisabled();
  unavailable = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No plan assigned: the fair-use defaults apply.")).toBeVisible();
  fireEvent.change(screen.getByRole("combobox", { name: "Plan" }), { target: { value: "9" } });
  expect(screen.getByRole("button", { name: "Save plan" })).toBeEnabled();
});
