import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { hubEntries } from "./settingsHubCatalog";
import { orderedSettingsSections, settingsGroups } from "./settingsSections";

/** Sections that the per-space settings builders emit but that once lived in no group (UI audit P1-1/P1-2). */
const BUILT_SECTIONS = ["displays", "eraser", "wallet", "joining"];

describe("every per-space settings section is reachable", () => {
  it("lists each built section in a settings group so the nav does not drop it", () => {
    expect(orderedSettingsSections(BUILT_SECTIONS).sort()).toEqual([...BUILT_SECTIONS].sort());
    const grouped = settingsGroups().flatMap(group => group.items);
    for (const id of BUILT_SECTIONS) expect(grouped).toContain(id);
  });

  it("offers each one in the settings hub search", () => {
    expect(hubEntries(BUILT_SECTIONS, []).map(entry => entry.id).sort()).toEqual([...BUILT_SECTIONS].sort());
  });

  it("keeps the section ids built in makerspaceSettingsSections inside a group", () => {
    const source = readFileSync(join(process.cwd(), "src/features/staff/makerspaceSettingsSections.tsx"), "utf8");
    const grouped = settingsGroups().flatMap(group => group.items);
    const built = [...source.matchAll(/\{ id: "([a-z-]+)", title:/g)].map(match => match[1]);
    expect(built.length).toBeGreaterThan(5);
    for (const id of built) expect(grouped).toContain(id);
  });
});

describe("analytics connections have a Settings hub home (UX-FIX-2 P3-3)", () => {
  it("lists tab:analytics under Integrations and offers it in hub search", () => {
    expect(settingsGroups().find(group => group.key === "integrations")?.items).toContain("tab:analytics");
    expect(hubEntries([], ["analytics"]).map(entry => entry.id)).toContain("tab:analytics");
  });
});
