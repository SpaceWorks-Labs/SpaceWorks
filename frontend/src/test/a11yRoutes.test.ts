// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

import { a11yScreens } from "../../e2e/a11y/allRoutes";
import { groups } from "../../e2e/ui-overlap/routes";

const spec = () => readFileSync(join(process.cwd(), "e2e", "a11y", "all-routes.spec.ts"), "utf8");

// aud-a11y F2: the axe sweep and the ui-overlap screen list cannot drift apart.
it("runs axe on every non-utility screen of the ui-overlap sweep", () => {
  const listed = groups.flatMap(({ name, screens }) => screens.filter(screen => screen.project !== "utility")
    .map(screen => `${name}: ${screen.name} ${screen.path}`));
  const covered = a11yScreens.map(({ group, screen }) => `${group}: ${screen.name} ${screen.path}`);
  expect(covered).toEqual(listed);
  expect(listed.length).toBeGreaterThan(100);
});

it("checks WCAG 2.2 AA over every listed screen, once at phone width", () => {
  const source = spec();
  expect(source).toMatch(/for \(const \{ group, screen \} of a11yScreens\)/);
  expect(source).toMatch(/"wcag22aa"/);
  expect(source).toMatch(/width: 375/);
});
