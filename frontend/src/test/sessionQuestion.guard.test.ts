// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

/**
 * screens-08-r2 F1: `refreshAccessToken` answers false for a refusal and for an outage alike, so a page that shows a
 * sign-in form on `false` asks signed-in people to sign in whenever the server is down. Pages ask through
 * `features/auth/sessionCheck` (`checkSession`, `restoreSession`, `useSessionCheck`), which tells the two apart.
 * A new direct caller must move there, or be listed here with the reason it cannot show a sign-in form by mistake.
 */
const NEXT_READ = "ignores the answer; its next signed-in read refreshes again, and staffFetch turns an outage into a retryable error";
const REVIEWED: Record<string, string> = {
  "features/auth/sessionCheck.ts": "the check itself",
  "features/cards/VerifyStaffPanel.tsx": "optional staff panel: shows nothing, never a sign-in",
  "features/inventory/useRestoreMemberSession.ts": "reads refreshUnreachable; an outage never counts as signed out",
  "features/events/MemberEventHistoryPage.tsx": NEXT_READ,
  "features/events/MemberEventTicketPage.tsx": NEXT_READ,
  "features/events/OrganizationEventAdmission.tsx": NEXT_READ,
  "features/events/ticketing/MemberSeriesPassPage.tsx": NEXT_READ,
  "features/events/ticketing/TicketClaimPage.tsx": NEXT_READ,
  "features/machine-jobs/useMemberIdentity.ts": NEXT_READ,
  "features/members/MemberBorrowingHistoryPage.tsx": NEXT_READ,
  "features/members/wallet/api.ts": NEXT_READ,
  "features/organizations/idProgrammes/JoinPage.tsx": "ignores the answer; reads refreshUnreachable before it shows the sign-in panel",
  "lib/api/client.ts": "staffFetch: throws session_unknown on an outage",
  "lib/api/sessionTokens.ts": "the definition",
};

const root = join(__dirname, "..");
const files = (dir: string): string[] => readdirSync(dir).flatMap(name => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? files(path) : /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
});

it("asks about the session through sessionCheck", () => {
  const callers = files(root).filter(path => /\brefreshAccessToken\(/.test(readFileSync(path, "utf8")))
    .map(path => relative(root, path).split(sep).join("/")).sort();
  expect(callers).toEqual(Object.keys(REVIEWED).sort());
}, 60_000);
