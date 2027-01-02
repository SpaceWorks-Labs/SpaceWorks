// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

/**
 * Decision 2089: every navigation to a server-supplied address goes through `lib/urlSafety.ts`
 * (`safeExternalUrl` for checkout and identity providers, `safeStorageUrl` for this deployment's
 * signed downloads, `safeAppRedirect` for a registered OAuth redirect). This guard lists every
 * `location.assign/replace(`, `window.open(`, `.location.href =`, `startDownload(` and `leave(url` whose argument is not a string
 * literal or a `/`-relative template, per file. A new call site fails here until it is reviewed and
 * recorded below with the check it relies on.
 */
const REVIEWED: Record<string, { sites: number; why: string }> = {
  "features/auth/AccountRestoreSocial.tsx": { sites: 1, why: "safeExternalUrl (identity provider)" },
  "features/auth/GithubAppCallbackPage.tsx": { sites: 1, why: "hands this page's own URL back to the app" },
  "features/auth/hostedIdp.ts": { sites: 1, why: "safeExternalUrl (identity provider)" },
  "features/auth/HostedIdpCallbackPage.tsx": { sites: 3, why: "returnTo passed through safeReturnPath (same-origin path)" },
  "features/auth/reauthenticationSocial.ts": { sites: 1, why: "safeExternalUrl (identity provider)" },
  "features/auth/socialLink.ts": { sites: 1, why: "safeExternalUrl (identity provider)" },
  "features/auth/socialSdk.ts": { sites: 2, why: "safeExternalUrl (identity provider)" },
  "features/cards/cardJobs.tsx": { sites: 1, why: "safeStorageUrl (card job file)" },
  "features/donations/DonatePage.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/donations/GuestGiftPage.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/finance/LedgerEntriesSection.tsx": { sites: 1, why: "safeStorageUrl (receipt)" },
  "features/finance/PayLinkPage.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/guestPasses/member/MyGuestPasses.tsx": { sites: 1, why: "safeDownloadOrExternalUrl (wallet pass)" },
  "features/kiosk/KioskReplayResolution.tsx": { sites: 1, why: "same-origin kiosk path checked in place" },
  "features/kiosk/publicDesk.ts": { sites: 1, why: "the desk's own path, stored by this origin in sessionStorage" },
  "features/events/ticketing/useLeavingPage.ts": { sites: 1, why: "callers pass a checked address; each `leave(url` call is listed" },
  "lib/unsavedWork.ts": { sites: 1, why: "startDownload: callers pass a checked address; each call is listed" },
  "features/machine-jobs/MemberJobsShell.tsx": { sites: 1, why: "internal route" },
  "features/members/ArchivedPayments.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/members/MemberArea.tsx": { sites: 2, why: "internal route; afterSignIn is safeReturnPath" },
  "features/members/MemberEventFeedback.tsx": { sites: 1, why: "safeStorageUrl (certificate file)" },
  "features/members/MemberPayments.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/members/RestrictedPayments.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/members/useMemberReturn.ts": { sites: 1, why: "safeReturnPath (same-origin path)" },
  "features/members/apiAccess/OAuthConsentPage.tsx": { sites: 1, why: "safeAppRedirect (server-matched redirect URI)" },
  "features/members/certificates/certificateApi.ts": { sites: 1, why: "safeStorageUrl (certificate file)" },
  "features/members/memberCard/api.ts": { sites: 1, why: "a blob: URL this page created" },
  "features/members/wallet/api.ts": { sites: 2, why: "safeDownloadOrExternalUrl (wallet pass)" },
  "features/publicPages/CanonicalPageRedirect.tsx": { sites: 1, why: "both callers parse the URL and refuse non-http(s) and credentials" },
  "features/shop/ShopCheckout.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/shop/ShopGuestPayOnline.tsx": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/staff/BackupRestorePanel.tsx": { sites: 1, why: "safeStorageUrl (one-use API link)" },
  "features/staff/DirectLoanList.tsx": { sites: 1, why: "safeStorageUrl (evidence photo)" },
  "features/staff/machineDocumentsApi.ts": { sites: 1, why: "safeStorageUrl (machine document)" },
  "features/staff/MakerspacePaymentSettings.tsx": { sites: 1, why: "safeExternalUrl (payment provider onboarding)" },
  "features/staff/WarrantySection.tsx": { sites: 1, why: "safeStorageUrl (warranty document)" },
  "features/staff/hostingPlan/spacePlanApi.ts": { sites: 1, why: "safeExternalUrl (checkout)" },
  "features/staff/panels/ProcurementReceipts.tsx": { sites: 1, why: "safeStorageUrl (receipt)" },
  "features/staff/platformConsole/openSpaceTab.ts": { sites: 1, why: "internal route" },
  "features/staff/platformParity/selfhostMovesApi.ts": { sites: 1, why: "safeStorageUrl (one-use API link)" },
  "features/staff/platformSpaces/HealthCardView.tsx": { sites: 1, why: "internal route" },
  "lib/telemetry/boundary.ts": { sites: 2, why: "a history target the browser already resolved same-origin" },
  "lib/webAnalytics.ts": { sites: 1, why: "a history target the browser already resolved same-origin" },
  // line-web-02-r3 F6: the events sites that were pending another lane.
  "features/events/hackathonSubmissions/ProgrammeCharges.tsx": { sites: 1, why: "safeCheckoutUrl (checkout; safeExternalUrl)" },
  "features/events/ticketing/AddonOnlyShop.tsx": { sites: 1, why: "safeExternalUrl (checkout), else the internal orders route" },
  "features/events/ticketing/EventTicketShop.tsx": { sites: 1, why: "safeExternalUrl (checkout), else the internal orders route" },
  "features/events/ticketing/MemberSeriesPassPage.tsx": { sites: 1, why: "safeCheckoutUrl (checkout; safeExternalUrl)" },
  "features/inventory/PublicEventDetailPage.tsx": { sites: 1, why: "internal route" },
  "features/staff/EventCertificateActions.tsx": { sites: 1, why: "safeStorageUrl in useCertificateDownload's mutationFn (certificate file)" },
  "features/staff/eventBadges/BadgeFileActions.tsx": { sites: 1, why: "a blob: URL this page created" },
  "features/staff/eventCredentials/IssuedCertificatesList.tsx": { sites: 1, why: "safeStorageUrl (certificate file)" },
};

/**
 * Sites in areas another lane owns (line-web-02-r2 response, "Follow-up for another area"). They stay
 * listed so the guard notices when they change; each should move to REVIEWED once wrapped.
 */
const PENDING_OTHER_LANE: Record<string, number> = {};

// `startDownload` (lib/unsavedWork) and `useLeavingPage`'s `leave` navigate for their callers, so callers count too.
const NAVIGATION = /(?:location\.(?:assign|replace)|window\.open|(?<!function )startDownload)\(\s*(?!["']|`\/|\))|(?<![.\w])leave\((?=url\b)|\.location\.href\s*=\s*(?!["'])/g;

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (!["test", "census", "__tests__", "__conditions__", "generated", "locales"].includes(name)) walk(path, out);
    } else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) && !/\.d\.ts$/.test(name)) out.push(path);
  }
  return out;
}

it("every navigation to a non-literal address is reviewed and checked", () => {
  const src = join(process.cwd(), "src");
  const found: Record<string, number> = {};
  for (const path of walk(src)) {
    const file = relative(src, path).split(sep).join("/");
    if (file === "lib/urlSafety.ts") continue;
    const sites = readFileSync(path, "utf8").match(NAVIGATION)?.length ?? 0;
    if (sites) found[file] = sites;
  }
  const expected = { ...Object.fromEntries(Object.entries(REVIEWED).map(([file, row]) => [file, row.sites])), ...PENDING_OTHER_LANE };
  expect(found).toEqual(expected);
}, 30_000);

it("reviewed files that claim a urlSafety check import it", () => {
  const src = join(process.cwd(), "src");
  const missing = Object.entries(REVIEWED)
    .filter(([, row]) => /^safe\w+Url|^safeAppRedirect/.test(row.why))
    .filter(([file, row]) => !readFileSync(join(src, file), "utf8").includes(row.why.split(" ")[0]))
    .map(([file]) => file);
  expect(missing).toEqual([]);
});
