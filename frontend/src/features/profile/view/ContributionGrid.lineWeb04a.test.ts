/** line-web-04a P2-F8: a day missing from the list does not shift later days onto the wrong weekday. */
import { expect, it } from "vitest";
import { weekColumns } from "./ContributionGrid";

it("keeps Thursday in the Thursday row when Wednesday is missing", () => {
  // 2026-12-06 is a Sunday; the 9th (Wednesday) is left out by the server.
  const days = ["2026-12-06", "2026-12-07", "2026-12-08", "2026-12-10"].map(date => ({ date, count: 1 }));
  const [week] = weekColumns(days);
  expect(week[4]?.date).toBe("2026-12-10");
  expect(week[3]).toEqual({ date: "2026-12-09", count: 0 });
});
