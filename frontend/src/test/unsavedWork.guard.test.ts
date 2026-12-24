import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/** Decision 2270: one guard asks before typed work is lost. This test keeps every other way of asking out, and lists the
 *  forms that do not tell the guard about their typed text yet (`unsavedWork.baseline.json`, which may only shrink). */
const SRC = join(__dirname, "..");
const BASELINE = join(__dirname, "unsavedWork.baseline.json");
function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!["node_modules", "generated", "test"].includes(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec|dev)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}
const files = sources(SRC).map(full => ({ name: relative(SRC, full).split("\\").join("/"), text: readFileSync(full, "utf8") }));
const offenders = (pattern: RegExp, allowed: string[]) => files.filter(file => pattern.test(file.text) && !allowed.includes(file.name)).map(file => file.name);

/** The ways a file tells the guard about its unsaved text, directly or through a shared part that does. */
const REGISTERS = /useUnsaved\w*\(|useServerDraft\(|<UnsavedWork\b|<Settings(?:Editor)?Actions\b|<DirtySaveBar\b|confirmDiscard=|leaveGuard=/;
const TYPED = /<textarea\b|<input\b(?![^>]*type="(?:checkbox|radio|file|hidden|search)")|<(?:MarkdownEditor|RichTextEditor|FormBuilderV2)\b/;
const FORM = /<form\b|<FormPageLayout\b|<textarea\b/;
/** Shared stations clear themselves for the next person, and sign-in screens hold nothing worth a question. */
const EXEMPT = /^features\/(?:kiosk|auth)\//;

describe("unsaved work", () => {
  it("is asked about only by the shared guard, never by the browser's own confirm box or a second listener", () => {
    expect(offenders(/window\.confirm\(/, [])).toEqual([]);
    expect(offenders(/addEventListener\(\s*["']beforeunload["']/, ["lib/unsavedWork.ts", "features/kiosk/publicDesk.ts"])).toEqual([]);
    // React Router supports one blocker at a time: a second one would silently switch the first off.
    expect(offenders(/useBlocker\(/, ["lib/LeaveGuard.tsx"])).toEqual([]);
  });

  it("every form with typed text tells the guard, apart from the known list", () => {
    const missing = files.filter(({ name, text }) => name.endsWith(".tsx") && !EXEMPT.test(name) && FORM.test(text) && TYPED.test(text)
      && /useState|useReducer/.test(text) && !REGISTERS.test(text)).map(file => file.name).sort();
    if (process.env.UPDATE_UNSAVED_BASELINE) writeFileSync(BASELINE, `${JSON.stringify(missing, null, 2)}\n`);
    const known = JSON.parse(readFileSync(BASELINE, "utf8")) as string[];
    // New form: call `useUnsavedWork(dirty)` from lib/unsavedWork. Fixed form: take it off the list.
    expect(missing.filter(name => !known.includes(name))).toEqual([]);
    expect(known.filter(name => !missing.includes(name))).toEqual([]);
  });
});
