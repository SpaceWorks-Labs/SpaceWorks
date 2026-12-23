import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** line-web-03-r2 F6 (P2-F1, decision 2100): a message once shipped as "Scan the tool?s QR label" because a
 *  curly apostrophe was lost to a lossy encoding on the way into the source. This guard reads every
 *  `locales/<lang>/messages.po` and fails on the two marks such a conversion leaves: U+FFFD, and a `?` standing
 *  where an apostrophe or quote belongs. Comment lines (`#.` placeholder notes quote code such as `row?.name`)
 *  are not message text and are skipped. */
const LOCALES = join(__dirname, "..", "locales");
const REPLACEMENT = "�";
// A `?` between two letters ("tool?s", "don?t", "Werkzeug?s") is never punctuation in prose.
const INNER_QUESTION = /\p{L}\?\p{L}/u;
const APOSTROPHE_OR_QUOTE = /['‘’‚‛ʼ"“”„«»]/u;

type Entry = { line: number; fields: Record<string, string> };
type Artefact = { line: number; reason: string; text: string };

function entries(po: string): Entry[] {
  const found: Entry[] = [];
  let current: Entry | undefined;
  let field = "";
  const lines = po.split("\n");
  for (let index = 0; index < lines.length; index += 1) {
    const text = lines[index].trimEnd();
    const start = /^(msgctxt|msgid|msgid_plural|msgstr(?:\[\d+\])?) "(.*)"$/.exec(text);
    if (start) {
      field = start[1];
      // An entry opens at msgctxt, or at a msgid that does not follow its own msgctxt.
      if (!current || field === "msgctxt" || (field === "msgid" && "msgid" in current.fields)) {
        current = { line: index + 1, fields: {} };
        found.push(current);
      }
      current.fields[field] = start[2];
    } else if (current && field && /^".*"$/.test(text)) {
      current.fields[field] += text.slice(1, -1);
    } else if (!text) {
      field = "";
    }
  }
  return found;
}

const questionMarks = (value: string) => (value.match(/\?/g) ?? []).length;

function catalogueArtefacts(po: string): Artefact[] {
  const artefacts: Artefact[] = [];
  po.split("\n").forEach((text, index) => {
    if (text.includes(REPLACEMENT)) artefacts.push({ line: index + 1, reason: "U+FFFD replacement character", text });
  });
  for (const entry of entries(po)) {
    const source = entry.fields.msgid ?? "";
    for (const [name, value] of Object.entries(entry.fields)) {
      if (INNER_QUESTION.test(value)) artefacts.push({ line: entry.line, reason: `${name}: "?" between letters`, text: value });
      else if (name.startsWith("msgstr") && APOSTROPHE_OR_QUOTE.test(source) && questionMarks(value) > questionMarks(source)) {
        artefacts.push({ line: entry.line, reason: `${name}: "?" where the msgid has an apostrophe or quote`, text: value });
      }
    }
  }
  return artefacts;
}

// The message as it shipped before the round-1 fix (git: PublicToolScanPanel.tsx before 15129345d).
const PRE_FIX = [
  "msgid \"Scan the tool?s QR label, add a return photo and notes, then confirm.\"",
  "msgstr \"Scan the tool?s QR label, add a return photo and notes, then confirm.\"",
].join("\n");

describe("translation catalogues carry no encoding artefacts (line-web-03-r2 F6)", () => {
  it("fails on the pre-fix scan-panel message and on the other artefact shapes", () => {
    expect(catalogueArtefacts(PRE_FIX).map(artefact => artefact.reason))
      .toEqual(['msgid: "?" between letters', 'msgstr: "?" between letters']);
    expect(catalogueArtefacts(`msgid "Can't save"\nmsgstr "Kann nicht ?speichern?"`))
      .toEqual([expect.objectContaining({ reason: 'msgstr: "?" where the msgid has an apostrophe or quote' })]);
    expect(catalogueArtefacts(`msgid "Tool"\nmsgstr "Werkzeug�"`)).toEqual([expect.objectContaining({ reason: "U+FFFD replacement character" })]);
    // A wrapped message is joined before it is checked.
    expect(catalogueArtefacts(`msgid ""\n"Scan the tool"\n"?s label"\nmsgstr ""`)).toHaveLength(1);
  });

  it("passes real punctuation: questions, query strings and code in comments", () => {
    const fine = [
      "#. placeholder {0}: row.data?.member_number",
      "msgid \"Are you still coming? Tell us.\"",
      "msgstr \"Kommst du noch? Sag Bescheid.\"",
      "",
      "msgid \"Used in join links (?unit={0}). It can't change.\"",
      "msgstr \"Used in join links (?unit={0}). It can't change.\"",
    ].join("\n");
    expect(catalogueArtefacts(fine)).toEqual([]);
  });

  it.each(readdirSync(LOCALES, { withFileTypes: true }).filter(entry => entry.isDirectory()).map(entry => entry.name))(
    "locales/%s/messages.po is clean", locale => {
      const po = readFileSync(join(LOCALES, locale, "messages.po"), "utf8");
      expect(entries(po).length).toBeGreaterThan(100);
      expect(catalogueArtefacts(po)).toEqual([]);
    },
  );
});
