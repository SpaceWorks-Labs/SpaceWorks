import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/** Decision 2270: one guard asks before typed work is lost. This test keeps every other way of asking out, and lists the
 *  forms that do not tell the guard about their typed text yet (`unsavedWork.baseline.json`, which may only shrink). */
const SRC = join(__dirname, "..");
const BASELINE = join(__dirname, "unsavedWork.baseline.json");
/** The list may never be longer than this. Lower it when forms are fixed; raising it needs a reason in the commit. */
const LONGEST = 130;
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
const REGISTERS = /\buse(?:UnsavedWork|UnsavedDraft|UnsavedForm|UnsavedGuard|UnsavedChanges|ServerDraft)(?:<[^;()]*>)?\(|<(?:UnsavedWork|SettingsActions|SettingsEditorActions|DirtySaveBar|PlatformConfigurationSection)\b|\bconfirmDiscard=|\bleaveGuard=/;
const TYPED = /<textarea\b|<input\b(?![^>]*type="(?:checkbox|radio|file|hidden|search|range|color)")|<(?:MarkdownEditor|RichTextEditor|FormBuilderV2|CustomFormFields|FormV2Fields)\b/;
const HOLDER = /<form\b|<FormPageLayout\b|<textarea\b|<(?:Modal|ConfirmDialog)\b/;
/** Fields that only draw a parent's draft are the parent's to report: a file counts when it keeps state or has its own form. */
const OWNER = /\b(?:useState|useReducer)\b|<form\b|<FormPageLayout\b/;
/** The shared dialog notices text typed in its own fields (decision 2317), unless it is told not to. */
const DIALOG = /<(Modal|ConfirmDialog|ActionDialog|FlowLayout(?= presentation="dialog"))\b(?:(?!guardTyping=\{false\}|<\/\1>)[\s\S])*<\/\1>/g;
const CONFIRM = /\bwindow\s*(?:\.\s*|\[["'])confirm\b/;
export const misses = (text: string) => {
  const outside = code(text).replace(DIALOG, "");
  return OWNER.test(outside) && HOLDER.test(outside) && TYPED.test(outside) && !REGISTERS.test(outside);
};
/** Shared stations clear themselves for the next person, and sign-in screens hold nothing worth a question. */
const EXEMPT = /^features\/(?:kiosk|auth)\/|^features\/inventory\/Public(?:SelfCheckoutPage|ToolScanPanel)\.tsx$/;

/** Parts with a state of their own (a chosen tab, an open list) that only draw a parent's draft: the parent is the one that tells. */
const DRAWN_BY: Record<string, string> = {
  "features/staff/EventWebsiteLayout.tsx": "features/staff/EventWebsiteEditor.tsx",
  "features/donations/GiverFieldsets.tsx": "features/donations/DonatePage.tsx",
  "features/staff/panels/ProcurementMoveForms.tsx": "features/staff/panels/ProcurementMoveModal.tsx",
  "features/staff/OperationalNoticeSettings.tsx": "features/staff/PlatformConfigurationSection.tsx",
};

/** Files that are one dialog from top to bottom, with the form handed over in `work={...}`: the shared dialog notices the typing. */
const WHOLE_DIALOG = ["features/staff/PaymentRefundDialog.tsx", "features/staff/RefundReceiptAmendDialog.tsx", "features/staff/refunds/RefundDecisionDialog.tsx",
  "features/staff/panels/ProcurementMoveModal.tsx"];

/** Editors that stay on screen after a save. In a dialog they must be marked `data-unwatched`, else the dialog's own watching
 *  sees the saved text as typed and asks for nothing (leave-guard-r3 F1). */
const STAYS = /\buseServerDraft\b|<(?:SettingsActions|SettingsEditorActions|DirtySaveBar)\b/;
/** A bar of buttons holds no field of its own; the editor around it is the one to mark. */
const DRAWS = /\buseServerDraft\b|<(?:form|input|select|textarea)\b/;
type Source = { name: string; text: string };
export function watchedEditors(all: Source[]): string[] {
  const parts = all.filter(file => file.name.endsWith(".tsx") && !file.name.startsWith("components/"));
  const home = new Map(parts.flatMap(file => [...file.text.matchAll(/export (?:default )?(?:function|const) ([A-Z]\w+)/g)].map(hit => [hit[1], file] as const)));
  const used = (text: string) => [...text.matchAll(/<([A-Z]\w+)/g)].flatMap(hit => home.get(hit[1]) ?? []);
  const found = new Set<string>();
  for (const file of parts) for (const [dialog] of file.text.matchAll(DIALOG)) {
    const seen = new Set<Source>([file]);
    const queue = used(dialog);
    for (let part = queue.pop(); part; part = queue.pop()) {
      if (seen.has(part)) continue;
      seen.add(part);
      if (STAYS.test(part.text) && DRAWS.test(part.text) && !/data-unwatched/.test(part.text)) found.add(part.name);
      queue.push(...used(part.text.replace(DIALOG, "")));
    }
  }
  return [...found].sort();
}

describe("unsaved work", () => {
  it("an editor that stays open in a dialog after a save is not watched by the dialog", () => {
    expect(watchedEditors(files)).toEqual([]);
    const editor = (mark: string) => ({ name: "Rules.tsx", text: `export function Rules() { useServerDraft(a); return <form${mark}><input /></form>; }` });
    const page = { name: "Page.tsx", text: '<Modal open title="x"><Middle /></Modal>' }, middle = { name: "Middle.tsx", text: "export function Middle() { return <Rules />; }" };
    expect(watchedEditors([page, middle, editor("")])).toEqual(["Rules.tsx"]);
    expect(watchedEditors([page, middle, editor(' data-unwatched=""')])).toEqual([]);
    expect(watchedEditors([{ ...page, text: '<Modal open guardTyping={false} title="x"><Rules /></Modal>' }, editor("")])).toEqual([]);
  });

  it("is asked about only by the shared guard, never by the browser's own confirm box or a second listener", () => {
    // The superadmin's "continue with this change?" is about a write in a paused space, not about leaving; it must answer at once.
    expect(offenders(CONFIRM, ["features/platformNotices/SuperadminSpaceGuard.tsx"])).toEqual([]);
    expect(offenders(/addEventListener\(\s*["']beforeunload["']/, ["lib/unsavedWork.ts", "features/kiosk/publicDesk.ts"])).toEqual([]);
    // React Router supports one blocker at a time: a second one would silently switch the first off.
    expect(offenders(/useBlocker\(/, ["lib/LeaveGuard.tsx"])).toEqual([]);
  });

  it("every form with typed text tells the guard, apart from the known list", () => {
    const missing = files.filter(({ name, text }) => name.endsWith(".tsx") && !EXEMPT.test(name) && !DRAWN_BY[name] && !WHOLE_DIALOG.includes(name) && misses(text)).map(file => file.name).sort();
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

  it.each(WHOLE_DIALOG)("%s is only a dialog that watches its own fields", name => {
    const text = code(files.find(file => file.name === name)?.text ?? "");
    expect(text).toMatch(/\breturn \(?\s*<FlowLayout presentation="dialog"/);
    expect(text).not.toMatch(/guardTyping=\{false\}/);
  });

  it("a part that leaves the telling to its parent has a parent that tells", () => {
    const text = (name: string) => code(files.find(file => file.name === name)?.text ?? "");
    for (const [part, parent] of Object.entries(DRAWN_BY)) {
      expect(text(part), part).toMatch(/\bonChange\b/);
      // A parent that is one watched dialog tells by being one (checked above).
      if (!WHOLE_DIALOG.includes(parent)) expect(text(parent), parent).toMatch(REGISTERS);
    }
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
    ["a page form beside a guided dialog", '<form><input /></form><FlowLayout presentation="dialog" open><input /></FlowLayout>', true],
    ["a guided dialog", '<form><FlowLayout presentation="dialog" open><input /></FlowLayout></form>', false],
    ["a guided page", '<FlowLayout><form><input /></form></FlowLayout>', true],
    ["fields drawn for a parent's form", '<div><textarea value={a} /></div>', false],
    ["only choices", '<form><input type="checkbox" /></form>', false],
  ])("judges %s", (_name, text, expected) => { expect(misses(text)).toBe(expected); });

  it("sees a confirm box that is not called on the spot", () => {
    expect(CONFIRM.test("const ask = window.confirm.bind(window)")).toBe(true);
    expect(CONFIRM.test('window["confirm"]("x")')).toBe(true);
  });
});
