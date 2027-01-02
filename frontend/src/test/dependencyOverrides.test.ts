// @vitest-environment node

import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

const { packages } = JSON.parse(
  readFileSync(new URL("../../package-lock.json", import.meta.url), "utf8"),
) as { packages: Record<string, { version: string }> };

it.each([
  ["cross-spawn", "7.1.2"],
  ["minimatch", "11.0.10"],
  ["qs", "6.16.1"],
  ["typed-rest-client", "3.1.3"],
  ["websocket-driver", "0.8.3"],
])("locks every copy of %s to %s", (name, version) => {
  const versions = Object.entries(packages)
    .filter(([path]) => path.split("/").at(-1) === name)
    .map(([, entry]) => entry.version);

  expect([...new Set(versions)]).toEqual([version]);
});
