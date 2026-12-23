import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** line-web-placeholders (decision 2174, line-web-02-r4 F10): a translator sees `{0}` and cannot tell a name from
 *  a count. Lingui names a placeholder only when the message interpolates a plain identifier, so a member expression
 *  or a call must go in as `ph({ name: value })` (or a well-named local const). Zero is the target, not a baseline.
 *  JSX tag placeholders (`<0>…</0>`) and the plural `#` are not arguments and stay allowed. */
const LOCALES = join(__dirname, "..", "locales");
/** An ICU argument whose name is only digits: `{0}` or the value of `{0, plural, …}`. */
const POSITIONAL = /\{\s*\d+\s*[,}]/;

/** Each entry's msgid and msgstr, with wrapped continuation lines joined. */
function poEntries(po: string): { msgid: string; msgstr: string }[] {
  const lines = po.split(/\r?\n/);
  const entries: { msgid: string; msgstr: string }[] = [];
  const read = (index: number, prefix: string): [string, number] => {
    let value = lines[index].slice(prefix.length + 2, -1);
    let last = index;
    while (lines[last + 1]?.startsWith("\"")) { last += 1; value += lines[last].slice(1, -1); }
    return [value, last];
  };
  for (let index = 0; index < lines.length; index += 1) {
    if (!lines[index].startsWith("msgid \"")) continue;
    const [msgid, idEnd] = read(index, "msgid");
    const [msgstr, strEnd] = lines[idEnd + 1]?.startsWith("msgstr \"") ? read(idEnd + 1, "msgstr") : ["", idEnd];
    if (msgid) entries.push({ msgid, msgstr });
    index = strEnd;
  }
  return entries;
}

const positionalMsgids = (po: string) => poEntries(po).filter(({ msgid }) => POSITIONAL.test(msgid)).map(({ msgid }) => msgid);
const positionalMsgstrs = (po: string) => poEntries(po).filter(({ msgstr }) => POSITIONAL.test(msgstr)).map(({ msgid }) => msgid);

describe("Lingui catalogue carries no positional placeholders (line-web-placeholders)", () => {
  it("flags {0} and {0, plural, …} and passes names, # and tag placeholders", () => {
    const po = [
      "msgid \"Loading {0}…\"", "msgstr \"Loading {0}…\"", "",
      "msgid \"{0, plural, one {# hour} other {# hours}}\"", "msgstr \"\"", "",
      "msgid \"Loading {reportTitle}…\"", "msgstr \"Loading {reportTitle}…\"", "",
      "msgid \"{hours, plural, one {# hour} other {# hours}}\"", "msgstr \"\"", "",
      "msgid \"Read the <0>guide</0> for {name}\"", "msgstr \"\"", "",
      "msgid \"\"", "\"Wrapped {1}\\n\"", "\"line\"", "msgstr \"\"",
    ].join("\n");
    expect(positionalMsgids(po)).toEqual(["Loading {0}…", "{0, plural, one {# hour} other {# hours}}", "Wrapped {1}\\nline"]);
  });

  it("locales/en/messages.po has no msgid with a positional placeholder", () => {
    expect(positionalMsgids(readFileSync(join(LOCALES, "en", "messages.po"), "utf8"))).toEqual([]);
  });

  it.each(readdirSync(LOCALES, { withFileTypes: true }).filter(entry => entry.isDirectory()).map(entry => entry.name))(
    "locales/%s/messages.po has no message text (msgstr, which carries an explicit-id source) with a positional placeholder", locale => {
      expect(positionalMsgstrs(readFileSync(join(LOCALES, locale, "messages.po"), "utf8"))).toEqual([]);
    },
  );
});
