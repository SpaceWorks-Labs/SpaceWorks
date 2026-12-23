// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { conditionalStatusSites } from "./liveRegionScan";

/**
 * Decision 2178: the line-web-02-r6 live-region guard over all of `src/`. `liveRegions.baseline.json` lists the
 * conditionally mounted `role="status"` sites that existed when the guard landed (fixed in the aud-a11y lane before 1.0,
 * result messages first). It may only shrink: a new site, or one more site in a listed file, fails; a fixed site fails
 * until its count is lowered or its file removed from the baseline. `features/events` has its own guard with reasons.
 *
 * line-web-02-r7 F1: "no new site can land" is a rule about the TOTAL, so the total is pinned here as a ratchet.
 * The JSON's counts must sum to exactly `BASELINE_SITES`. Raising the JSON therefore means raising this named
 * constant, in review, next to this comment; fixing a site means lowering both. A file split (the 300-line rule) may
 * move counts between entries in the JSON, as long as the total does not change.
 * r8 F1: recounted once with the AST scanner, the only raise this ratchet allows.
 * aud-a11y: all 506 sites fixed with `components/ui/LiveStatus` (the text goes to the always-mounted `LiveAnnouncer`
 * region: main.tsx for every route, Modal and DetailDrawer inside their own layer). The baseline is now empty: use
 * `LiveStatus` for a status message that mounts with its text.
 */
const BASELINE_SITES = 0;

it("adds no conditionally mounted status region outside the baseline", () => {
  const baseline = JSON.parse(readFileSync(join(process.cwd(), "src", "test", "liveRegions.baseline.json"), "utf8")) as Record<string, number>;
  const total = Object.values(baseline).reduce((sum, sites) => sum + sites, 0);
  expect(total, "the baseline total is a ratchet: lower BASELINE_SITES when you fix a site; never raise it").toBe(BASELINE_SITES);
  const found = conditionalStatusSites(join(process.cwd(), "src"), file => file.startsWith("features/events/"));
  const added = Object.entries(found).filter(([file, sites]) => sites > (baseline[file] ?? 0));
  expect(added, "new conditionally mounted role=\"status\" sites: mount the node first, or drop the role").toEqual([]);
  const fixed = Object.entries(baseline).filter(([file, sites]) => (found[file] ?? 0) < sites);
  expect(fixed, "fixed sites still listed: lower or remove them in src/test/liveRegions.baseline.json").toEqual([]);
});
