import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/** Decision 2270: one guard asks before typed work is lost. This test keeps every other way of asking out, and lists the
 *  forms that do not tell the guard about their typed text yet (`unsavedWork.baseline.json`, which may only shrink). */
const SRC = join(__dirname, "..");
const BASELINE = join(__dirname, "unsavedWork.baseline.json");
/** The list may never be longer than this. Lower it when forms are fixed; raising it needs a reason in the commit. */
const LONGEST = 184;
function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!["node_modules", "generated", "test"].includes(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec|dev)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}
/** Words in a comment prove nothing. `//` right after a colon or a quote belongs to an address. */
const code = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\/])\/\/.*$/gm, "$1");
const files = sources(SRC).map(full => ({ name: relative(SRC, full).split("\\").join("/"), text: code(readFileSync(full, "utf8")) }));
const offenders = (pattern: RegExp, allowed: string[]) => files.filter(file => pattern.test(file.text) && !allowed.includes(file.name)).map(file => file.name);

/** The ways a file tells the guard about its unsaved text, directly or through a shared part that does. */
const REGISTERS = /\buse(?:UnsavedWork|UnsavedDraft|UnsavedChanges|ServerDraft)(?:<[^;()]*>)?\(|<(?:UnsavedWork|SettingsActions|SettingsEditorActions|DirtySaveBar)\b|\bconfirmDiscard=|\bleaveGuard=/;
const TYPED = /<textarea\b|<input\b(?![^>]*type="(?:checkbox|radio|file|hidden|search|range|color)")|<(?:MarkdownEditor|RichTextEditor|FormBuilderV2|CustomFormFields|FormV2Fields)\b/;
const HOLDER = /<form\b|<FormPageLayout\b|<textarea\b|<(?:Modal|ConfirmDialog)\b/;
/** Fields that only draw a parent's draft are the parent's to report: a file counts when it keeps state or has its own form. */
const OWNER = /\b(?:useState|useReducer)\b|<form\b|<FormPageLayout\b/;
/** The shared dialog notices text typed in its own fields (decision 2317), unless it is told not to. */
const DIALOG = /<(Modal|ConfirmDialog)\b(?:(?!guardTyping=\{false\}|<\/\1>)[\s\S])*<\/\1>/g;
const CONFIRM = /\bwindow\s*(?:\.\s*|\[["'])confirm\b/;
export const misses = (text: string) => {
  const outside = code(text).replace(DIALOG, "");
  return OWNER.test(outside) && HOLDER.test(outside) && TYPED.test(outside) && !REGISTERS.test(outside);
};
/** Shared stations clear themselves for the next person, and sign-in screens hold nothing worth a question. */
const EXEMPT = /^features\/(?:kiosk|auth)\/|^features\/inventory\/Public(?:SelfCheckoutPage|ToolScanPanel)\.tsx$/;

describe("unsaved work", () => {
  it("is asked about only by the shared guard, never by the browser's own confirm box or a second listener", () => {
    // The superadmin's "continue with this change?" is about a write in a paused space, not about leaving; it must answer at once.
    expect(offenders(CONFIRM, ["features/platformNotices/SuperadminSpaceGuard.tsx"])).toEqual([]);
    expect(offenders(/addEventListener\(\s*["']beforeunload["']/, ["lib/unsavedWork.ts", "features/kiosk/publicDesk.ts"])).toEqual([]);
    // React Router supports one blocker at a time: a second one would silently switch the first off.
    expect(offenders(/useBlocker\(/, ["lib/LeaveGuard.tsx"])).toEqual([]);
  });

  it("every form with typed text tells the guard, apart from the known list", () => {
    const missing = files.filter(({ name, text }) => name.endsWith(".tsx") && !EXEMPT.test(name) && misses(text)).map(file => file.name).sort();
    if (process.env.UPDATE_UNSAVED_BASELINE) {
      writeFileSync(BASELINE, `${JSON.stringify(missing, null, 2)}\n`);
      throw new Error(`The list was written with ${missing.length} forms. Read the difference, then run the test without UPDATE_UNSAVED_BASELINE.`);
    }
    const known = JSON.parse(readFileSync(BASELINE, "utf8")) as string[];
    // New form: call `useUnsavedWork(dirty)` from lib/unsavedWork. Fixed form: take it off the list and lower LONGEST.
    expect(missing.filter(name => !known.includes(name))).toEqual([]);
    expect(known.filter(name => !missing.includes(name))).toEqual([]);
    expect(known.length).toBeLessThanOrEqual(LONGEST);
  });

  it.each([
    ["a form with nothing", '<form><input value={a} /></form>', true],
    ["only a word in a comment", '// useUnsavedWork(dirty)\n/* <UnsavedWork dirty /> */<form><textarea /></form>', true],
    ["an address, which is no comment", 'const a = "https://x.test"; useUnsavedWork(dirty); <form><input /></form>', false],
    ["a hook that registers nothing", 'useUnsavedSettingsGuard(ref); <form><input /></form>', true],
    ["a draft with a type argument", 'useServerDraft<Tax>(server); <form><input /></form>', false],
    ["a dialog, which notices by itself", '<Modal open title="x"><input value={a} /></Modal>', false],
    ["a dialog that opted out", 'const [a] = useState(""); <Modal open guardTyping={false} title="x"><input value={a} /></Modal>', true],
    ["a page form beside a dialog", '<form><input /></form><Modal open><input /></Modal>', true],
    ["fields drawn for a parent's form", '<div><textarea value={a} /></div>', false],
    ["only choices", '<form><input type="checkbox" /></form>', false],
  ])("judges %s", (_name, text, expected) => { expect(misses(text)).toBe(expected); });

  it("sees a confirm box that is not called on the spot", () => {
    expect(CONFIRM.test("const ask = window.confirm.bind(window)")).toBe(true);
    expect(CONFIRM.test('window["confirm"]("x")')).toBe(true);
  });
});
