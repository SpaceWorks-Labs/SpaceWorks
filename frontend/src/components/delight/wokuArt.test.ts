/// <reference types="node" />
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { WOKU, WOKU_POSES } from "./wokuArt";

const ALL = { ...WOKU, ...WOKU_POSES };

const FOLDER = "public/brand/woku";
// The ui-mascot brief: Woku files added beside the walk sheets (the poses) stay under about 400 KB in total.
const ADDED_BUDGET = 400 * 1024;
// The four walk sheets shipped before the ui-mascot lane (decision 306 addendum).
const WALK_SHEETS = ["woku-walk-left-dark.webp", "woku-walk-left.webp", "woku-walk-right-dark.webp", "woku-walk-right.webp"];

describe("Woku art map", () => {
  it("names only files that exist, light and dark for every kind", () => {
    for (const [kind, pair] of Object.entries(ALL)) {
      for (const path of [pair.light, pair.dark]) {
        expect(path, kind).toMatch(/^\/brand\/woku\//);
        expect(existsSync(`public${path}`), path).toBe(true);
      }
      expect(pair.dark, kind).not.toBe(pair.light);
    }
  });

  it("ships no unused Woku file and keeps the added art within budget", () => {
    const used = new Set(Object.values(ALL).flatMap(pair => [pair.light, pair.dark]).map(path => path.split("/").pop()));
    const files = readdirSync(FOLDER);
    expect(files.filter(name => !used.has(name))).toEqual([]);
    const added = files.filter(name => !WALK_SHEETS.includes(name)).reduce((sum, name) => sum + statSync(`${FOLDER}/${name}`).size, 0);
    expect(added).toBeLessThanOrEqual(ADDED_BUDGET);
  });

  it("is the only place screens get Woku paths from", () => {
    // The walk moment no longer pulls in the 404 pet (and its icon import) just for the map.
    expect(readFileSync("src/components/delight/WokuMoment.tsx", "utf8")).not.toContain("./NotFoundWoku");
    const screens = ["src/App.tsx", "src/features/public/FamilyHome.tsx", "src/features/public/MakerspacePage.tsx",
      "src/features/staff/StaffPanelErrorBoundary.tsx", "src/features/platformNotices/PausedSpacePage.tsx",
      "src/features/profile/username/ChooseUsernameGate.tsx"];
    for (const file of screens) expect(readFileSync(file, "utf8"), file).not.toContain("/brand/woku/");
  });
});
