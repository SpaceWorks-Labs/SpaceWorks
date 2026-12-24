import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ApplicationStatus } from "./ApplicationStatus";
import type { Application } from "./types";

vi.mock("../../../lib/charges", () => ({ useChargesOn: () => false }));

it("leaves only decline and withdraw to someone the event refuses, and names the team's loss", () => {
  const application = { state: "offered", allowed_actions: ["rsvp", "withdraw"], admission: {}, cohort_size: 3 } as unknown as Application;
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <ApplicationStatus application={application} leaveOnly pending={false} error={null} onAction={vi.fn()}
      onRepair={vi.fn()} onReapply={vi.fn()} onDateReview={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("button", { name: "Decline offer" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Accept offer" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Choose waitlist" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Withdraw application" }));
  expect(within(screen.getByRole("dialog")).getByText(/ends the entry of your whole team/)).toBeVisible();
});
