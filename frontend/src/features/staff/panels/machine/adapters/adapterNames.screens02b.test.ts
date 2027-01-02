import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

import { capabilityLabel, capabilityNames, logNames } from "./adapterCopy";

const folder = resolve(process.cwd(), "../backend/apps/devices/adapters/caps");
const sources = readdirSync(folder).filter(name => name.endsWith(".py")).map(name => readFileSync(resolve(folder, name), "utf8"));
const names = sources.map(text => /Capability\(\s*(?:name=)?"([^"]+)"/.exec(text)?.[1]).filter((name): name is string => Boolean(name));
const events = sources.flatMap(text => [...text.matchAll(/"([a-z_]+\.[a-z_]+)": ?obj/g)].map(match => match[1]));

it("every capability and event the server knows has plain words (screens-02b-r2 F11)", () => {
  expect(names.length).toBeGreaterThan(25);
  expect(names.filter(name => !(name in capabilityNames()))).toEqual([]);
  expect(events.length).toBeGreaterThan(10);
  expect(events.filter(name => !(name in logNames()))).toEqual([]);
  expect(capabilityLabel("locate.indicate")).toBe("Point at a shelf");
  expect(capabilityLabel("some.new_thing")).toBe("some new thing");
});
