import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ImportPreviewTable } from "./ImportSteps";

// backend-B15-r5 F3 (decision 2357): the values an import would empty are named before anybody confirms.
it("shows the term dates a row will get", () => {
  render(<ImportPreviewTable recordOnly={[]} skip={[]} onRecordOnly={vi.fn()} onSkip={vi.fn()} preview={{ headers: [], mapping: {},
    suggested_mapping: {}, counts: { create: 1, update: 0, skip: 0 }, total_rows: 1,
    rows: [{ row: 2, action: "create", reason: "", data: { email: "a@example.test" }, term: { starts_on: "2026-04-01", ends_on: null, ended: false } },
      { row: 3, action: "create", reason: "", data: { email: "b@example.test" }, term: { starts_on: "2023-01-01", ends_on: "2024-06-30", ended: true } }] }} />);
  expect(screen.getByText(/never ends/)).toBeVisible();
  expect(screen.getByText(/2024.*\(already ended\)/)).toBeVisible();
});

it("names per person what the file would clear", () => {
  render(<ImportPreviewTable recordOnly={[]} skip={[]} onRecordOnly={vi.fn()} onSkip={vi.fn()} preview={{ headers: [], mapping: {},
    suggested_mapping: {}, counts: { create: 0, update: 1, skip: 0 }, rows: [], total_rows: 60,
    clears: [{ row: 55, email: "a@example.test", fields: ["phone", "member_number"] }] }} />);
  expect(screen.getByText("Row 55, a@example.test: Phone, Member number")).toBeVisible();
});
