import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

/** UX-D (1.0.0 audit, condition H): copy that reached people in English whatever their language. Each row is a
 *  literal that used to be rendered raw (or a `t` evaluated at import time, before the locale is active). */
describe("UX-D: platform and shared copy goes through Lingui at render time", () => {
  it.each([
    ["./platformNotices/PausedSpacePage.tsx", ["title={PAUSED_TITLE}", "{reason || GENERIC_PAUSE_REASON}"]],
    ["./platformNotices/PlatformNoticeBanners.tsx", ["{READ_ONLY_LEAD}"]],
    ["./platformNotices/SuperadminSpaceGuard.tsx", ["return `You are acting"]],
    ["../lib/api/authErrorCopy.ts", ['"in about a minute"', "const COPY: Record", 'fallback = "Something went wrong']],
    ["./hosting/HostingRequestStatusPage.tsx", ['copy: "', 'const UNAVAILABLE = "', "const STATUS: Record"]],
    ["./hosting/HostingInvitePage.tsx", ['const EXPIRED = "', 'pendingLabel: "Sending']],
    ["./hosting/HostingRequestPage.tsx", ["{HOSTING_ACK}", `"Hosting requests aren't open right now."`]],
    ["./hosting/HostingResubmitFlow.tsx", ['lead: "Couldn', 'disabledReason: "Give']],
    ["./staff/platformSpaces/InvoiceDialogs.tsx", ['"Bank transfer"]']],
    ["./staff/platformSpaces/ActionDialog.tsx", [`"That didn't work. Try again."`, "hint={reason.hint ?? `"]],
    // Copy that promised something the screen does not do (lookup is by exact user name, never email).
    ["./staff/platformConsole/PlatformAccessPage.tsx", ["Search by username or email"]],
    ["./platformOverview/PlatformOverviewPage.tsx", ['"Active members"]', '"the beginning"', "toLocaleDateString("]],
  ])("%s has no raw English left", (path, banned) => {
    const source = read(path);
    for (const literal of banned) expect(source, literal).not.toContain(literal);
  });
});
