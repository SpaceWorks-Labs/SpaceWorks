/** space-clock-r2 F5 (loans): a loan's due day is the space's day in the ledger (each row its own space's) and on the
 *  public stats page. 2026-12-19T12:30Z is 20 December in Pacific/Chatham. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { CurrentLoansSection } from "../../stats/StatsSections";
import { formatDate } from "./LedgerParts";

const due = "2026-12-19T12:30:00Z";

it("formats a ledger row's due day on its space's clock", () => {
  expect(formatDate(due, "Pacific/Chatham")).toBe("Dec 20, 2026");
  expect(formatDate(due, "America/New_York")).toBe("Dec 19, 2026");
});

it("shows a current loan's due day on the space's clock", () => {
  render(<CurrentLoansSection timeZone="Pacific/Chatham" loans={[{ item_name: "Drill", holder_name: "Ada", since: null, due } as never]} />);
  expect(screen.getByText("Due Dec 20, 2026")).toBeVisible();
});
