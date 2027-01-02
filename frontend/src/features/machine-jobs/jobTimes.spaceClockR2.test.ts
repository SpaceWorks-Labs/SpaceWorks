/** space-clock-r2 F5 (machine jobs): the estimate beyond a day and the earliest needed-by day are the space's, since the
 *  server compares a needed-by day with the space's today (`machines/job_risk.py`). */
import { expect, it } from "vitest";

import { detailsProblem, emptyDraft, todayIso } from "./jobDraft";
import { etaWhen } from "./types";

const zone = "Pacific/Chatham";
const now = new Date("2026-12-19T12:30:00Z"); // 20 December, 02:15 in Chatham; still 19 December west of it

it("takes today from the space's calendar", () => {
  expect(todayIso(now, zone)).toBe("2026-12-20");
  expect(detailsProblem({ ...emptyDraft, title: "Part", neededBy: "2026-12-19" }, undefined, undefined, now, zone))
    .toBe("The needed-by date can't be in the past.");
});

it("gives a far estimate on the space's clock and names its zone", () => {
  expect(etaWhen("2026-12-22T12:30:00Z", now, minutes => `${minutes} min`, zone)).toBe("Wed, about 02:15 GMT+13:45");
});
