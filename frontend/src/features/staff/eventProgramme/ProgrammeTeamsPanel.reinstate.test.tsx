import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { hasUnsavedWork } from "../../../lib/unsavedWork";
import { ProgrammeTeamsPanel } from "./ProgrammeTeamsPanel";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, memberRequest: vi.fn() }));
vi.mock("./sessionScope", () => ({ sessionScope: () => ["actor-17"] }));

// leave-guard-r4 F1: the card kept "ineligible" after a reinstate, so the next saved review disqualified the project again.
it("a reinstated project shows the server's eligibility, and the next review does not disqualify it again", async () => {
  let triage = "pending", version = 3;
  const reviews: { triage: string }[] = [];
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method) {
      const body = JSON.parse(String(init.body));
      if (path.includes("/triage/")) { reviews.push(body); triage = body.triage; } else triage = "eligible";
      version += 1;
      return { id: 5, version, restored_assignments: 0, skipped_assignments: 0 };
    }
    const results = path.includes("/submissions/")
      ? [{ id: 5, team_name: "Copper", title: "Sensor", state: "locked", version, triage, allowed_actions: ["triage"], assets: [] }] : [];
    return { count: results.length, next: null, previous: null, results };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProgrammeTeamsPanel eventId={42} canTriage /></QueryClientProvider>);

  fireEvent.change(await screen.findByLabelText("Eligibility"), { target: { value: "ineligible" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Late" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save project review" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Disqualify project" }));
  fireEvent.click(await screen.findByRole("button", { name: "Reinstate…" }));
  const dialog = within(await screen.findByRole("dialog"));
  fireEvent.change(dialog.getByLabelText(/^Reason/), { target: { value: "Our mistake" } });
  fireEvent.click(dialog.getByRole("button", { name: "Reinstate project" }));

  expect(await screen.findByLabelText("Eligibility")).toHaveValue("eligible");
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Checked" } });
  fireEvent.click(screen.getByRole("button", { name: "Save project review" }));
  await waitFor(() => expect(reviews.map(review => review.triage)).toEqual(["ineligible", "eligible"]));
});
