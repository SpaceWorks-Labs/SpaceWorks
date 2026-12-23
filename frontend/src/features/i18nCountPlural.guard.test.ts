import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/** screens-09 F23: a counted noun goes through `plural()`, so "1 uses" cannot be shown and a language with other
 *  plural forms can be translated. This reads each `t` message for a count placeholder followed by a plural noun. */
const DIRECTORIES = ["finance", "incidents", "shop", "supervised-sessions"];
const MESSAGE = /\bt`((?:[^`\\$]|\\.|\$(?!\{)|\$\{(?:[^{}]|\{[^{}]*\})*\})*)`/g;
const COUNTED = /\$\{(?:ph\(\{ (\w+):(?:[^{}]|\{[^{}]*\})*\}\)|(\w+))\} (?:[a-z-]+ ){0,2}?[a-z-]+s\b/g;
const COUNT_NAME = /(count|days|hours|minutes|people|actions|uses|total)$/i;

const countedNouns = (text: string) => [...text.matchAll(MESSAGE)].flatMap(([, message]) =>
  [...message.matchAll(COUNTED)].filter(([, named, plain]) => COUNT_NAME.test(named ?? plain)).map(([match]) => match));

function sources(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap(entry => entry.isDirectory()
    ? /^__/.test(entry.name) ? [] : sources(join(directory, entry.name))
    : /\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$/.test(entry.name) ? [join(directory, entry.name)] : []);
}

describe("counted nouns use plural() (screens-09 F23)", () => {
  it("catches a count glued to a plural noun and passes other placeholders", () => {
    expect(countedNouns("t`${count} uses so far`")).toHaveLength(1);
    expect(countedNouns("t`within ${ph({ returnsDays: shop.returns_days })} days of payment`")).toHaveLength(1);
    expect(countedNouns("t`Led by ${ph({ name: row.name })} always`")).toEqual([]);
    expect(countedNouns("plural(count, { one: \"# use\", other: \"# uses\" })")).toEqual([]);
  });

  it.each(DIRECTORIES)("features/%s has none", directory => {
    expect(sources(join(__dirname, directory)).flatMap(file => countedNouns(readFileSync(file, "utf8"))
      .map(match => `${relative(__dirname, file)}: ${match}`))).toEqual([]);
  });
});
