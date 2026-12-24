import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { memberRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { ApplicationReviewsPage } from "./ApplicationReviewsPage";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), memberRequest: vi.fn() }));
vi.mock("../../help/PageHelp", () => ({ PageHelp: () => null }));

it("retries a failed list of reviews and says what a review still needs (screens-05 F22, F31)", async () => {
  let down = true;
  vi.mocked(memberRequest).mockImplementation(async path => {
    if (path.includes("my-application-reviews")) return [{ id: 1, event_id: 7, event_title: "Workshop", name: "Review", criteria: [{ key: "idea", label: "Idea" }] }];
    if (down) { down = false; throw new StructuredApiError(500, { detail: "Broken" }); }
    return { assignments: [{ id: 2, state: "assigned", allowed_actions: ["submit"], application: { id: 4, alias: "Applicant A", answers: [] } }] };
  });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ApplicationReviewsPage /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open" }));
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Submit review" })).toHaveAccessibleDescription("Score every question first.");
});

it("renders answer labels and refreshes stage counts only after confirmed recusal", async () => {
  let recused = false;
  const request = vi.mocked(memberRequest);
  request.mockImplementation(async (path, init) => {
    if (init?.method === "POST") { recused = true; return {}; }
    if (path.includes("my-application-reviews")) return [{ id: 1, event_id: 7, event_title: "Workshop",
      name: "Review", assigned: recused ? 0 : 1, submitted: 0, criteria: [] }];
    return { assignments: [{ id: 2, state: recused ? "recused" : "assigned", allowed_actions: recused ? [] : ["submit"],
      application: { id: 4, alias: "Applicant A", answers: [{ id: "q", type: "single_choice", label: "Material",
        value: { option_id: "option-a" }, display_labels: ["Wood"] }] } }] };
  });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><ApplicationReviewsPage /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Open" }));
  expect(await screen.findByText("Wood")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "I have a conflict" }));
  expect(recused).toBe(false);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Recuse myself" }));
  await screen.findByText("Conflict declared");
  fireEvent.click(screen.getByRole("button", { name: "All my stages" }));
  expect(await screen.findByText("0 to review, 0 done")).toBeVisible();
});
