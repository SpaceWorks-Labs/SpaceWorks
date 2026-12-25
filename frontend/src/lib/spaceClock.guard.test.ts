import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/** space-clock-r2 (decisions 2306, 2332, 2339): a time a person types is read on some clock. Each screen that types a
 *  time (`datetime-local`) or reads the browser's offset (`getTimezoneOffset`) either goes through the shared helpers
 *  (`wallTimeToIso` / `isoToWallTime`, or the event time input) or is listed here with the clock it means. A new one
 *  fails until it is classified, so no screen falls back to the reader's clock unseen. The lists may only shrink. */
const CLASSIFIED: Record<string, string> = {
  // History: when something happened, typed by staff; it stays on the reader's clock (2306).
  "features/finance/eventPayouts/PayoutRecording.tsx": "history (money paid, labelled UTC)",
  "features/incidents/IncidentFields.tsx": "history (when it happened)",
  "features/staff/panels/machine/MaintenanceTab.tsx": "history (maintenance performed at)",
  "features/staff/panels/machine/UsageAttributionFields.tsx": "history (usage recorded)",
  "features/staff/repairs/StepDialog.tsx": "history (a repair step's recorded time)",
  "features/staff/RefundReceiptAmendDialog.tsx": "history (money received)",
  "features/staff/RefundReceiptFields.tsx": "history (money received)",
  "features/staff/SettlementDialog.tsx": "history (money received)",
  "features/staff/sponsors/DeskGiftForm.tsx": "history (gift received)",
  "features/staff/sponsors/GiftActions.tsx": "history (gift received)",
  // Not a space's clock.
  "features/finance/eventPayouts/PayoutHolds.tsx": "labelled UTC (payout review)",
  "features/staff/membershipLifecycle/InviteLinksManager.tsx": "admin expiry timestamp",
  "features/staff/platformParity/IpRuleForm.tsx": "platform",
  "features/staff/platformSpaces/AnnouncementForm.tsx": "platform",
  "features/staff/platformSpaces/ScheduleDialog.tsx": "platform",
  // Converted elsewhere, on the space's clock.
  "features/community/notices/NoticeForm.tsx": "sends starts_local/ends_local; the server reads them on the space's clock",
  "features/staff/BookingRequests.tsx": "filters converted by useSpaceBookings (bookingsApi.ts)",
  "features/staff/pricing/DiscountEditor.tsx": "converted by discountForm.ts",
  "features/staff/StaffBookingAvailability.tsx": "toLocalInput: unused export kept under 2157 (space-clock L3)",
  // Event times: screens-01a's area (leads in space-clock-r2.response.md).
  "features/events/stagedForms/formPayload.ts": "event clock (screens-01a)",
  "features/forms/ItineraryInput.tsx": "event clock, names the zone (screens-01a)",
  "features/staff/mentorDesk/MentorSettingsPanel.tsx": "event contributor desk (screens-01a lead)",
  "features/staff/mentorDesk/PostingEditor.tsx": "event contributor desk (screens-01a lead)",
  "features/staff/mentorDesk/ShiftEditor.tsx": "event contributor desk (screens-01a lead)",
};

const ROOT = join(__dirname, "..");
const SHARED = /\b(wallTimeToIso|isoToWallTime|EventTimeInput|EventDateTimeInput)\b/;
/** Code, not prose: an input type or a call, so a comment that mentions either is not counted. */
const TYPED = /["']datetime-local["']/;
const OFFSET = /\.getTimezoneOffset\(/;
const needs = (text: string) => OFFSET.test(text) || (TYPED.test(text) && !SHARED.test(text));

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
