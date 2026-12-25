/** space-clock-r2 F2, decision 2339: the browser reads a typed time on the clock-change night as the server does
 *  (`backend/apps/makerspaces/local_time.py` `_wall_bound`): a time that comes twice is the first, and a time that does
 *  not exist moves forward by the length of the gap. The table is the server's own answers for the same cases
 *  (backend/tests/makerspaces/test_wall_bound_table_space_clock_r2.py). */
import { describe, expect, it } from "vitest";

import { isoToWallTime, wallTimeToIso } from "./format";

const cases: [zone: string, typed: string, instant: string][] = [
  ["America/New_York", "2026-03-08T02:00", "2026-03-08T07:00:00.000Z"], // gap: 03:00 -04
  ["America/New_York", "2026-03-08T02:30", "2026-03-08T07:30:00.000Z"], // gap: 03:30 -04
  ["America/New_York", "2026-03-08T02:59", "2026-03-08T07:59:00.000Z"],
  ["America/New_York", "2026-11-01T01:30", "2026-11-01T05:30:00.000Z"], // twice: the first
  ["America/New_York", "2026-07-01T09:00", "2026-07-01T13:00:00.000Z"],
  ["Europe/Berlin", "2026-03-29T02:30", "2026-03-29T01:30:00.000Z"],
  ["Europe/Berlin", "2026-10-25T02:30", "2026-10-25T00:30:00.000Z"],
  ["America/Santiago", "2026-09-06T00:00", "2026-09-06T04:00:00.000Z"], // the change is at midnight: 01:00 -03
  ["America/Santiago", "2026-09-06T00:30", "2026-09-06T04:30:00.000Z"],
  ["America/Santiago", "2026-04-04T23:30", "2026-04-05T02:30:00.000Z"],
  ["Australia/Lord_Howe", "2026-10-04T02:15", "2026-10-03T15:45:00.000Z"], // a half-hour change
  ["Australia/Lord_Howe", "2026-04-05T01:45", "2026-04-04T14:45:00.000Z"],
  ["Pacific/Chatham", "2026-09-27T03:00", "2026-09-26T14:15:00.000Z"],
  ["Pacific/Chatham", "2026-04-05T03:00", "2026-04-04T13:15:00.000Z"],
  ["Pacific/Chatham", "2026-12-20T02:15", "2026-12-19T12:30:00.000Z"],
  ["Pacific/Apia", "2011-12-30T12:00", "2011-12-30T22:00:00.000Z"], // a whole day skipped
  ["Asia/Kolkata", "2026-12-20T02:15", "2026-12-19T20:45:00.000Z"], // a zone without a change
];

describe("wallTimeToIso on the clock-change night", () => {
  it.each(cases)("%s %s is %s", (zone, typed, instant) => {
    expect(wallTimeToIso(typed, zone)).toBe(instant);
  });

  it("gives back the same moment when a first or only occurrence is opened and saved unchanged", () => {
    for (const [zone, , instant] of cases) expect(wallTimeToIso(isoToWallTime(instant, zone), zone)).toBe(instant);
  });
});
