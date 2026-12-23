import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";

import { IssueRecord } from "./IssueRecord";
import type { IssueDetail } from "./repairsApi";

const send = (id: number, status: string, failure_code = "") =>
  ({ id, contact_id: id, contact_name: `Tech ${id}`, channel: "email", status, failure_code, sent_at: "2026-12-01T10:00:00Z" });

it("shows a waiting message as waiting and only a real failure as failed (backend-B21 F3)", () => {
  const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", title: "Lens",
    state: "assigned", viewer_role: "manager", assignees: [], events: [], photos: [], parts: [], created_at: "2026-12-01T10:00:00Z",
    dispatches: [send(1, "queued"), send(2, "sending"), send(3, "delivered"), send(4, "failed", "email_not_sent"),
      send(5, "failed", "email_pending")] } as unknown as IssueDetail;
  render(<MemoryRouter><IssueRecord issue={issue} /></MemoryRouter>);
  expect(screen.getAllByText("Waiting to be sent")).toHaveLength(1);
  expect(screen.getAllByText("Not confirmed")).toHaveLength(2);
  expect(screen.getAllByText("Sent")).toHaveLength(1);
  expect(screen.getAllByText(/^Failed/)).toHaveLength(1);
  expect(screen.getByText("Failed: email not sent")).toBeVisible();
});
