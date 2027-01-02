import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api";
import { ApplicationStatus } from "./ApplicationStatus";
import type { Application } from "./types";

vi.mock("../../../lib/charges", () => ({ useChargesOn: () => false }));
vi.mock("./AnswerDateReview", () => ({ AnswerDateReview: () => null }));
vi.mock("./HostConsentRepair", () => ({ HostConsentRepair: () => null }));

it.each([
  ["Choose waitlist", "Join the waitlist", "waitlist"],
  ["Decline offer", "Decline offer", "decline"],
])("confirms %s and names the whole team's loss", (button, confirm, action) => {
  const onAction = vi.fn();
  const application = { state: "offered", allowed_actions: [], admission: {}, cohort_size: 3 } as unknown as Application;
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <ApplicationStatus application={application} pending={false} error={null} onAction={onAction}
      onRepair={vi.fn()} onReapply={vi.fn()} onDateReview={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: button }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByText(/Your whole team loses this offer/)).toBeVisible();
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: confirm }));
  expect(onAction).toHaveBeenCalledExactlyOnceWith(action);
});

it.each([
  ["stage_incomplete", "Complete the required stage forms before continuing."],
  ["stage_policy_invalid", "A required stage form could not be opened. Ask the event organisers to review its schedule."],
])("shows RSVP refusal 409 %s with its next step", (code, message) => {
  const error = new StructuredApiError(409, { code, detail: "Readiness refused." });
  const application = { state: "offered", allowed_actions: [], admission: {} } as unknown as Application;
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <ApplicationStatus application={application} pending={false} error={error} onAction={vi.fn()}
      onRepair={vi.fn()} onReapply={vi.fn()} onDateReview={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("alert")).toHaveTextContent(message);
  expect(screen.getByRole("button", { name: "Accept offer" })).toBeEnabled();
});
