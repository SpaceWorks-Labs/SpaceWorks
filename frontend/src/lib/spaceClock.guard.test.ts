import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/** space-clock-r2/r3 (decisions 2306, 2332, 2339): a time a person types is read on some clock. Each screen that types a
 *  time (`datetime-local`), reads the browser's offset (`getTimezoneOffset`) or turns a picked day into a moment on the
 *  browser's clock (``new Date(`${day}T00:00`)`` then sent) either goes through the shared helpers (`wallTimeToIso` /
 *  `isoToWallTime`, or the event time input) or is listed here with the clock it means. A new one fails until it is
 *  classified, so no screen falls back to the reader's clock unseen. Every reason was checked against its code
 *  (space-clock-r3 F6). The list may only shrink. */
const CLASSIFIED: Record<string, string> = {
  // History: when something happened, typed by staff; it stays on the reader's clock (2306).
  "features/incidents/IncidentFields.tsx": "history (when it happened)",
  "features/staff/panels/machine/MaintenanceTab.tsx": "history (maintenance performed at)",
  "features/staff/panels/machine/UsageAttributionFields.tsx": "history (usage recorded)",
  "features/staff/RefundReceiptAmendDialog.tsx": "history (money returned)",
  "features/staff/RefundReceiptFields.tsx": "history (money returned)",
  "features/staff/SettlementDialog.tsx": "history (money received)",
  "features/staff/sponsors/DeskGiftForm.tsx": "history (gift received)",
  "features/staff/sponsors/GiftActions.tsx": "history (gift received)",
  // Not a space's clock.
  "features/finance/eventPayouts/PayoutHolds.tsx": "labelled UTC (payout review)",
  "features/finance/eventPayouts/PayoutRecording.tsx": "labelled UTC (payout paid at)",
  "features/forms/ItineraryInput.tsx": "the traveller's own device zone, named in the label: an itinerary is not a time of the space",
  "features/staff/platformParity/IpRuleForm.tsx": "platform",
  "features/staff/platformSpaces/AnnouncementForm.tsx": "platform",
  "features/staff/platformSpaces/ScheduleDialog.tsx": "platform",
  // Converted elsewhere, on the space's clock.
  "features/community/notices/NoticeForm.tsx": "sends starts_local/ends_local; the server reads them on the space's clock",
  "features/staff/BookingRequests.tsx": "filters converted by useSpaceBookings (bookingsApi.ts)",
  "features/staff/pricing/DiscountEditor.tsx": "converted by discountForm.ts",
  "features/staff/StaffBookingAvailability.tsx": "toLocalInput: unused export kept under 2157 (space-clock L3)",
  "features/events/stagedForms/formPayload.ts": "localDateTime reads the browser's offset and has no caller; event instants come from EventTimeInput (utcInstant)",
  // A picked day sent as the reader's midnight, on purpose.
  "features/staff/panels/AuditLogFilters.tsx": "log times and their filter days are both on the reader's clock (2306)",
  "features/staff/groupings/groupingsApi.ts": "log times and their filter days are both on the reader's clock (2306)",
};

/** `localDateIn()` without a zone is the reader's own day (space-clock-r6 F2): only where the day is not a space's. */
const READERS_DAY: Record<string, string> = {
  "features/profile/edit/AchievementsEditor.tsx": "a person's own achievements, on their own day",
  "features/staff/platformSpaces/InvoiceDialogs.tsx": "platform",
};

const ROOT = join(__dirname, "..");
const SHARED = /\b(wallTimeToIso|typedInstant|isoToWallTime|EventTimeInput|EventDateTimeInput)\b/;
/** Code, not prose: an input type or a call, so a comment that mentions either is not counted. */
const TYPED = /["']datetime-local["']/;
const OFFSET = /\.getTimezoneOffset\(/;
/** A picked day read as the browser's midnight (no Z, no offset) in a file that sends a moment. */
const DAY_TO_MOMENT = /(new Date|Date\.parse)\(`\$\{[^}]+\}T[\d:]+`\)/;
const needs = (text: string) => OFFSET.test(text) || (TYPED.test(text) && !SHARED.test(text))
  || (DAY_TO_MOMENT.test(text) && text.includes(".toISOString("));

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (entry.name !== "generated") sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}

it("every typed time and every browser offset goes through the clock helpers or is classified", () => {
  const unclassified = sources(join(ROOT, "features")).flatMap(file => {
    const text = readFileSync(file, "utf8");
    const path = relative(ROOT, file).split("\\").join("/");
    return needs(text) && !(path in CLASSIFIED) ? [path] : [];
  });
  expect(unclassified).toEqual([]);
});

it("lists only files that still need it", () => {
  const stale = Object.keys(CLASSIFIED).filter(path => !needs(readFileSync(join(ROOT, path), "utf8")));
  expect(stale).toEqual([]);
});

it("passes a zone to every helper that otherwise falls back to the browser's clock", () => {
  // `accessEndIso(day)` alone ended machine access on the reader's day (space-clock-r3 F1); a one-argument
  // `wallTimeToIso` or `isoToWallTime` is the same fault, and so is one of the form helpers of `clockChange.ts`.
  const oneArgument = /\b(accessEndIso|dayEndIso|wallTimeToIso|typedInstant|isoToWallTime|formTime|formInstant|formWall)\((?:[^(),]|\([^()]*\))*\)/g;
  const offenders = sources(join(ROOT, "features")).flatMap(file => [...readFileSync(file, "utf8").matchAll(oneArgument)]
    .map(match => `${relative(ROOT, file).split("\\").join("/")}: ${match[0]}`));
  expect(offenders).toEqual([]);
});

it("asks for the space's day, or says whose day it is", () => {
  const readers = sources(join(ROOT, "features")).filter(file => /\blocalDateIn\(\s*\)/.test(readFileSync(file, "utf8")))
    .map(file => relative(ROOT, file).split("\\").join("/"));
  expect(readers.sort()).toEqual(Object.keys(READERS_DAY).sort());
});
