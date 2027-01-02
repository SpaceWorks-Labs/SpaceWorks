// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

/**
 * screens-08-r4 F2: `logout` rejects when the server did not confirm, and the sign-in cookie may then still work. Seven
 * screens swallowed that and showed the ordinary signed-out page. Pages sign out through `features/auth/signOut`; a new
 * direct caller must move there, or be listed here with the way it tells the person.
 */
const REVIEWED: Record<string, string> = {
  "features/auth/signOut.ts": "the helper itself",
  "features/events/ticketing/TicketClaimPage.tsx": "stays on the page and shows the error",
  "features/kiosk/publicDesk.ts": "keeps the shared desk locked (decision 2243)",
  "features/members/RestrictedPayments.tsx": "stays on the page and says it could not sign out",
  "lib/api/sessionTokens.ts": "the definition",
};

const root = join(__dirname, "..");
const files = (dir: string): string[] => readdirSync(dir).flatMap(name => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? files(path) : /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
});

it("signs out through the shared helper", () => {
  const callers = files(root).filter(path => /(?<![\w/])logout\(/.test(readFileSync(path, "utf8")))
    .map(path => relative(root, path).split(sep).join("/")).sort();
  expect(callers).toEqual(Object.keys(REVIEWED).sort());
}, 60_000);
