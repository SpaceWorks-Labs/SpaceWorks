import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { HandoverQueueHome } from "./DashboardAnalyticsWidgets";

const queues = { ready_to_issue: 1, due_returns: 0, pickups: 2, due_today: 0, overdue: 0, to_record: 0 };

it("offers no Pickups tile when the job-pickup tab is not open to this desk (machine service off) (UX-B 1.0.0)", () => {
  render(<MemoryRouter><HandoverQueueHome slug="lab" queues={queues} allowedTabs={["requests", "direct", "payments"]} /></MemoryRouter>);
  expect(screen.getByRole("link", { name: /Ready to issue/ })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /^Pickups/ })).toBeNull();
});

it("keeps the Pickups tile when the handover tab is allowed", () => {
  render(<MemoryRouter><HandoverQueueHome slug="lab" queues={queues} allowedTabs={["requests", "handover"]} /></MemoryRouter>);
  expect(screen.getByRole("link", { name: /Pickups/ }).getAttribute("href")).toContain("handover");
});
