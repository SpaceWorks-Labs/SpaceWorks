import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { StagePlanner } from "./StagePlanner";
import type { Stage } from "./api";

vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));

const stage = { id: 19, version: 2, panel: [], assignment_seed: "seed", assignment_strategy: "balanced" } as unknown as Stage;
const base = "/admin/events/3/application-stages/19";
const request = vi.mocked(staffRequest);

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><StagePlanner eventId={3} stage={stage} /></QueryClientProvider>);
}

/** Everything else the planner reads is empty, in the shape the server uses. */
const nothing = (path: unknown) => String(path).includes("staff-grants") ? { count: 0, next: null, results: [] } : [];
beforeEach(() => { request.mockReset(); });

it("offers a reviewer who is on the second page of the event team (screens-03-r2b F1)", async () => {
  request.mockImplementation(async path => {
    if (String(path).includes("staff-grants")) return String(path).endsWith("page=2")
      ? { count: 25, next: null, results: [{ id: 25, user: 88, user_name: "Second Page Reviewer" }] }
      : { count: 25, next: "more", results: [{ id: 1, user: 41, user_name: "First Page Reviewer" }] };
    return [];
  });
  show();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Second Page Reviewer" }));
  expect(screen.getByRole("checkbox", { name: "First Page Reviewer" })).not.toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Save panel" }));
  await waitFor(() => expect(request.mock.calls.some(([path]) => path === `${base}/panel/`)).toBe(true));
  expect(JSON.parse(String(request.mock.calls.find(([path]) => path === `${base}/panel/`)![1]?.body)).reviewer_ids).toEqual([88]);
});

it("handles panel 404 not_found without identifying an unavailable account", async () => {
  request.mockImplementation(async path => {
    if (path === `${base}/panel/`) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    if (String(path).includes("eligible-members")) return { results: [{ member_id: 42, display_name: "Asha Rao" }] };
    return nothing(path);
  });
  show();
  fireEvent.change(screen.getByLabelText("Add a reviewer"), { target: { value: "Asha" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: /Asha Rao/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save panel" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The panel could not be saved. Check that each reviewer has an active account with access to this makerspace.");
  expect(alert).not.toHaveTextContent("42");
  expect(screen.getByRole("checkbox", { name: "Asha Rao" })).toBeChecked();
});

it("clears the displayed assignment plan on 409 plan_changed and allows a fresh preview", async () => {
  request.mockImplementation(async path => {
    if (path === `${base}/assignment-apply/`) throw new StructuredApiError(409, { code: "plan_changed", detail: "Conflict." });
    if (path === `${base}/assignment-preview/`) return { seed: "seed", strategy: "balanced", fingerprint: "first",
      applications: 1, pairs: [{ application_id: 4, reviewer_id: 42 }], deficits: [] };
    return nothing(path);
  });
  show();
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  fireEvent.click(await screen.findByRole("button", { name: "Apply this plan" }));
  fireEvent.click(screen.getByRole("button", { name: "Apply plan" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The assignment plan changed since the preview. Preview it again.");
  expect(screen.queryByRole("button", { name: "Apply this plan" })).toBeNull();
  expect(screen.getByRole("button", { name: "Preview" })).toBeEnabled();
});

it("asks before moving applications, and a failed release repeats only the release (screens-03 F16, S2)", async () => {
  let refuse = true;
  request.mockImplementation(async path => {
    if (path === `${base}/progress/`) return [{ application_id: 4, version: 7, alias: "Applicant 4A", reviews: 2, needed: 2, average: null }];
    if (String(path).endsWith("/application-decisions/stage/")) return { id: 31, version: 1 };
    if (String(path).endsWith("/application-decisions/release/") && refuse) { refuse = false; throw new StructuredApiError(503, { detail: "Busy." }); }
    return nothing(path);
  });
  show();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Applicant 4A" }));
  expect(screen.getByText("2 of 2 reviews")).toBeVisible();
  const sent = (suffix: string) => request.mock.calls.filter(([path]) => String(path).endsWith(suffix));
  fireEvent.click(screen.getByRole("button", { name: "Advance selected to the next stage" }));
  expect(sent("/stage/")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Move to the next stage" }));
  fireEvent.click(await screen.findByRole("button", { name: "Finish moving them" }));
  fireEvent.click(screen.getByRole("button", { name: "Move to the next stage" }));
  await waitFor(() => expect(sent("/release/")).toHaveLength(2));
  expect(sent("/application-decisions/stage/")).toHaveLength(1);
});

it("a failed progress list says so instead of staying empty (screens-03 F27)", async () => {
  request.mockImplementation(async path => { if (path === `${base}/progress/`) throw new StructuredApiError(500, { detail: "Progress could not be read." }); return nothing(path); });
  show();
  expect(await screen.findByText("Progress could not be read.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
});

it("tells a team that is not loaded yet, or cannot be loaded, from an empty one (screens-03-r3 F5)", async () => {
  let answer: (value: unknown) => void = () => undefined; let first = true;
  request.mockImplementation(async path => {
    if (!String(path).includes("staff-grants")) return [];
    if (first) { first = false; await new Promise(resolve => { answer = resolve; }); throw new StructuredApiError(500, { detail: "The team could not be read." }); }
    return { count: 0, next: null, results: [] };
  });
  show();
  expect(screen.getByText("The list of reviewers is not loaded yet.")).toBeVisible();
  expect(screen.queryByText("Nobody is on the event team yet. Add a reviewer here.")).toBeNull();
  await waitFor(() => expect(first).toBe(false));
  answer(null);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Nobody is on the event team yet. Add a reviewer here.")).toBeVisible();
  expect(screen.queryByText("The list of reviewers is not loaded yet.")).toBeNull();
});
