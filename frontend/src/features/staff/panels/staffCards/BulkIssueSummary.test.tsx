import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BulkIssueSummary } from "./BulkIssueSummary";

describe("BulkIssueSummary", () => {
  it("says the numbering pattern is exhausted, not that the person is ineligible", () => {
    render(<BulkIssueSummary result={{ issued: [], skipped: [{ membership_id: 7, reason: "card_number_exhausted" }] }} names={[]} onDismiss={vi.fn()} />);
    expect(screen.getByText("Staff member 7: no free card number; change the numbering pattern")).toBeTruthy();
    expect(screen.queryByText(/disabled or restricted/)).toBeNull();
  });

  it("says 1 card, not 1 cards (screens-02b F22)", () => {
    render(<BulkIssueSummary result={{ issued: [{} as never], skipped: [] }} names={[]} onDismiss={vi.fn()} />);
    expect(screen.getByText("1 card issued.")).toBeTruthy();
  });
});
