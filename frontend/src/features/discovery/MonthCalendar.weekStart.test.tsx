/** line-web-02-r3 F18: the month grid starts on the locale's first day of the week. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MonthCalendar } from "./MonthCalendar";

afterEach(() => vi.restoreAllMocks());

function headers(language: string) {
  vi.spyOn(navigator, "languages", "get").mockReturnValue([language]);
  render(<MonthCalendar month="2026-12" entries={[]} label="Events" />);
  const table = screen.getByRole("table");
  return { names: within(table).getAllByRole("columnheader").map(cell => cell.textContent), table };
}

describe("MonthCalendar week start", () => {
  it("starts on Sunday under en-US, with 1 December (a Tuesday) in the third column", () => {
    const { names, table } = headers("en-US");
    expect(names[0]).toBe("Sun");
    expect(names[6]).toBe("Sat");
    const first = within(table).getAllByRole("row")[1].querySelectorAll("td");
    expect(first[2].textContent).toContain("1");
    expect(first[1].textContent).toBe("");
  });
  it("starts on Monday under en-GB, with 1 December in the second column", () => {
    const { names, table } = headers("en-GB");
    expect(names[0]).toBe("Mon");
    expect(names[6]).toBe("Sun");
    const first = within(table).getAllByRole("row")[1].querySelectorAll("td");
    expect(first[1].textContent).toContain("1");
    expect(first[0].textContent).toBe("");
  });
});
