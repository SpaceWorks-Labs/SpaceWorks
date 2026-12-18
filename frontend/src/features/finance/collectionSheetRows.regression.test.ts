import { expect, it } from "vitest";
import { localToday, parsePasted, rowProblem, toInput } from "./collectionSheetRows";

it("flags a non-existent calendar date without rolling it into another month", () => {
  const today = "2026-12-01";
  const [row] = parsePasted('42,cash,"Ref, 12",31/04/2026', { method: "cash", date: today }, () => 1);
  expect(row).toMatchObject({ date: "2026-04-31", reference: "Ref, 12" });
  expect(rowProblem(row, [], today)).toBe("Use a real date like 2026-12-01.");
  expect(rowProblem({ ...row, date: "2026-02-30" }, [], today)).toBe("Use a real date like 2026-12-01.");
  expect(rowProblem({ ...row, date: "2024-02-29" }, [], today)).toBeNull();
});

it("dates past receipts at noon in the space and computes today in that zone", () => {
  const now = new Date("2026-12-01T20:00:00Z");
  expect(localToday(now, "Asia/Kolkata")).toBe("2026-12-02");
  expect(localToday(now, "America/Los_Angeles")).toBe("2026-12-01");
  const [row] = parsePasted("42,cash,ref,2026-12-01", { method: "cash", date: "2026-12-02" }, () => 1);
  expect(toInput(row, "2026-12-02", now, "Asia/Kolkata").received_at).toBe("2026-12-01T06:30:00.000Z");
});
