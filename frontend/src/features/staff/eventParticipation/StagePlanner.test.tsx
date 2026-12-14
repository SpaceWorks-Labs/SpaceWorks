import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { StagePlanner } from "./StagePlanner";
import type { Stage } from "./api";

vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));
vi.mock("../eventStaffGrantsApi", () => ({ useEventStaffGrants: () => ({ data: { results: [] } }) }));

const stage = { id: 19, version: 2, panel: [], assignment_seed: "seed", assignment_strategy: "balanced" } as unknown as Stage;
const base = "/admin/events/3/application-stages/19";
const request = vi.mocked(staffRequest);

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><StagePlanner eventId={3} stage={stage} /></QueryClientProvider>);
}

beforeEach(() => { request.mockReset(); });

it("handles panel 404 not_found without identifying an unavailable account", async () => {
  request.mockImplementation(async path => {
    if (path === `${base}/panel/`) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return [];
  });
  show();
  fireEvent.change(screen.getByLabelText("Add by account number"), { target: { value: "42" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  fireEvent.click(screen.getByRole("button", { name: "Save panel" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The panel could not be saved. Check that each reviewer has an active account with access to this makerspace.");
  expect(alert).not.toHaveTextContent("42");
  expect(screen.getByRole("checkbox", { name: "Account #42" })).toBeChecked();
});

it("clears the displayed assignment plan on 409 plan_changed and allows a fresh preview", async () => {
  request.mockImplementation(async path => {
    if (path === `${base}/assignment-apply/`) throw new StructuredApiError(409, { code: "plan_changed", detail: "Conflict." });
    if (path === `${base}/assignment-preview/`) return { seed: "seed", strategy: "balanced", fingerprint: "first",
      applications: 1, pairs: [{ application_id: 4, reviewer_id: 42 }], deficits: [] };
    return [];
  });
  show();
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  fireEvent.click(await screen.findByRole("button", { name: "Apply this plan" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The assignment plan changed since the preview. Preview it again.");
  expect(screen.queryByRole("button", { name: "Apply this plan" })).toBeNull();
  expect(screen.getByRole("button", { name: "Preview" })).toBeEnabled();
});
