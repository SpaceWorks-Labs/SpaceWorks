import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";

import { IssueRecord } from "./IssueRecord";
import type { IssueDetail } from "./repairsApi";

const send = (id: number, status: string, failure_code = "", sent_at = new Date().toISOString()) =>
  ({ id, contact_id: id, contact_name: `Tech ${id}`, channel: "email", status, failure_code, sent_at });

it("shows a waiting message as waiting and only a real failure as failed (backend-B21 F3)", () => {
  const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", title: "Lens",
    state: "assigned", viewer_role: "manager", assignees: [], events: [], photos: [], parts: [], created_at: "2026-12-01T10:00:00Z",
    dispatches: [send(1, "queued"), send(2, "sending"), send(3, "delivered"), send(4, "failed", "email_not_sent"),
      send(5, "failed", "email_pending"), send(6, "failed", "not_sent"), send(7, "queued", "", "2026-12-01T10:00:00Z")] } as unknown as IssueDetail;
  render(<MemoryRouter><IssueRecord issue={issue} /></MemoryRouter>);
  expect(screen.getAllByText("Waiting to be sent")).toHaveLength(1);
  expect(screen.getAllByText("Not confirmed")).toHaveLength(2);
  expect(screen.getAllByText("Sent")).toHaveLength(1);
  expect(screen.getAllByText("The message may have arrived. Ask the technician before you send it again.")).toHaveLength(2);
  expect(screen.getAllByText("Stuck")).toHaveLength(1);
  expect(screen.getByText("This has waited for more than an hour. The email log shows what holds it back.")).toBeVisible();
  expect(screen.getAllByText(/^Failed/)).toHaveLength(2);
  expect(screen.getByText("It never left. You can send it again.")).toBeVisible();
  expect(screen.getByText("Failed: the email could not be sent")).toBeVisible();
});

it.each([
  ["telegram_off", "Failed: this channel is switched off for the space"],
  ["sms_unconfigured", "Failed: this channel is not set up"],
  ["whatsapp_template_missing", "Failed: no WhatsApp template is chosen for this message"],
  ["template_rejected", "Failed: WhatsApp refused the message template"],
  ["connection_failed", "Failed: the message service could not be reached"],
  ["issue_not_open", "Failed: the repair was no longer open"],
  ["consent_withdrawn", "Failed: the technician can no longer be reached this way"],
  ["sender_not_allowed", "Failed: the sender no longer manages this repair"],
  ["http_418_teapot", "Failed"],
])("says why a message failed, never its code: %s (screens-04-r2 F6)", (code, text) => {
  const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", title: "Lens",
    state: "assigned", viewer_role: "manager", assignees: [], events: [], photos: [], parts: [], created_at: "2026-12-01T10:00:00Z",
    dispatches: [send(1, "failed", code)] } as unknown as IssueDetail;
  render(<MemoryRouter><IssueRecord issue={issue} /></MemoryRouter>);
  expect(screen.getByText(text)).toBeVisible();
});

it.each([
  ["reporter", "2026-12-02T10:00:00Z", / · reporter told$/],
  ["borrower", "2026-12-02T10:00:00Z", / · borrower told$/],
  ["reporter", null, /2026$|\d$|[AP]M$/i],
])("shows who heard of a rejection (%s, %s) (persona-fx-workshop-r2 F1)", (told_on_close, reporter_notified_at, text) => {
  const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", title: "Lens", resolution: "Normal wear.",
    state: "rejected", viewer_role: "manager", assignees: [], events: [], photos: [], parts: [], dispatches: [], created_at: "2026-12-01T10:00:00Z",
    closed_at: "2026-12-02T10:00:00Z", reporter_notified_at, told_on_close } as unknown as IssueDetail;
  render(<MemoryRouter><IssueRecord issue={issue} /></MemoryRouter>);
  const value = screen.getByText("Rejected").parentElement!;
  expect(value.textContent).toMatch(text);
  if (!reporter_notified_at) expect(value.textContent).not.toMatch(/told/);
});
