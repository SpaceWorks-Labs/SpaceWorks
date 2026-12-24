/** line-web-04a P2-F1 (skill levels and "Present" translatable, own ids in r2 F3), P2-F4 (event day in the event's zone),
 *  P2-F5 (no sentence ending in "at" when the event title is missing). */
process.env.TZ = "UTC";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { afterEach, expect, it } from "vitest";
import { eventRange, skillLevelLabel, SKILL_LEVELS, timelineRange } from "./profileFormat";
import { eventDate, verifiedSentence } from "./view/profileCopy";

const english = i18n.locale;
afterEach(() => { i18n.activate(english); });

it("translates the skill level names and the open timeline end", () => {
  i18n.loadAndActivate({ locale: "fr", messages: {
    "profile.skillLevel.familiar": "Notions", "profile.skillLevel.comfortable": "À l'aise",
    "profile.skillLevel.fluent": "Courant", "profile.timeline.present": "Aujourd'hui" } });
  expect(SKILL_LEVELS()).toEqual(["Notions", "À l'aise", "Courant"]);
  expect(skillLevelLabel(3)).toBe("Courant");
  expect(timelineRange("2023-03-01", null)).toMatch(/Aujourd'hui$/);
});

it("does not borrow the list-density translation of \"Comfortable\" (line-web-04a-r2 F3)", () => {
  // The density option in ListColumns has the source-text id; a German catalogue translates it "Großzügig".
  i18n.loadAndActivate({ locale: "de", messages: { [generateMessageId("Comfortable")]: "Großzügig",
    [generateMessageId("Present")]: "Anwesend" } });
  expect(SKILL_LEVELS()[1]).toBe("Comfortable");
  expect(timelineRange("2023-03-01", null)).not.toMatch(/Anwesend/);
});

it("shows an event's calendar day in the event's zone, not the viewer's", () => {
  // 18:30Z on 9 Sep is 00:00 on 10 Sep in India; the UTC viewer would read 9 Sep.
  expect(eventDate("2026-09-09T18:30:00Z", "Asia/Kolkata")).toMatch(/10/);
  expect(eventDate("2026-09-09T18:30:00Z", "Asia/Kolkata")).not.toMatch(/\b9\b/);
  expect(eventRange("2026-09-09T18:30:00Z", "2026-09-09T20:00:00Z", "Asia/Kolkata")).toMatch(/^10 Sep|^Sep 10/);
  // An unknown zone falls back to the viewer's instead of throwing.
  expect(eventDate("2026-09-09T12:00:00Z", "Not/AZone")).toMatch(/9/);
});

it("writes a whole sentence when a verified row has no event title", () => {
  for (const kind of ["award", "peoples_choice", "role", "speaker"] as const) {
    expect(verifiedSentence({ kind, verified_by: "Lab" })).not.toMatch(/\bat\s*$/);
  }
  expect(verifiedSentence({ kind: "speaker", verified_by: "Lab", event_title: "Maker Faire" })).toBe("Spoke at Maker Faire");
});
