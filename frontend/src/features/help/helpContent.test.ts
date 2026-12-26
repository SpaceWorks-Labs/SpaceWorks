import { describe, expect, it } from "vitest";
import { FEATURE_DEFINITIONS } from "../../lib/features";
import { RETIRED_FEATURES } from "../../lib/retiredFeatures";
import { STAFF_TAB_KEYS } from "../staff/staffAccess";
import { helpArticle, helpArticles, loadHelpLocale, parseArticle } from "./helpContent";
import { helpHref } from "./helpPaths";
import { helpLinkTargets, parseHelpBlocks } from "./helpMarkdown";
import { HELP_SCREENSHOTS } from "./helpScreenshots";
import { SECTION_BY_ID } from "./helpSections";
import { STAFF_SCREEN_HELP } from "./staffScreenHelp";

await loadHelpLocale("de");
const articles = helpArticles();

// Capability keys from release-2 lanes that are not in this base yet. Each article naming one is
// hidden in a space until the lane merges and the space switches it on. Empty this list as they land.
const PENDING_LANE_FEATURES = new Set<string>([]);
// Staff tabs with no article of their own.
const UNMAPPED_TABS = new Set<string>([]);

describe("help content", () => {
  it("parses every content file, with a known section and a unique id", () => {
    expect(articles.length).toBeGreaterThan(100);
    expect(new Set(articles.map(article => article.id)).size).toBe(articles.length);
    for (const article of articles) expect(SECTION_BY_ID.has(article.section), article.id).toBe(true);
  });

  it("gives every article numbered steps, a who-can-do-this note and an editorial screenshot slot", () => {
    for (const article of articles) {
      const blocks = parseHelpBlocks(article.body);
      expect(blocks.some(block => block.kind === "steps"), `${article.id} steps`).toBe(true);
      expect(blocks.some(block => block.kind === "screenshot"), `${article.id} screenshot`).toBe(true);
      expect(article.body, `${article.id} who note`).toMatch(/\*\*Who can do this:\*\*/);
      expect(article.summary, `${article.id} summary`).not.toBe("");
    }
  });

  it("maps reviewed screenshots only to real editorial keys with usable image dimensions", () => {
    const keys = new Set(articles.flatMap(article => parseHelpBlocks(article.body).flatMap(block => block.kind === "screenshot" ? [block.key] : [])));
    for (const [key, image] of Object.entries(HELP_SCREENSHOTS)) {
      expect(keys.has(key), key).toBe(true);
      expect(image.src, key).not.toBe("");
      expect(image.width, key).toBeGreaterThan(0);
      expect(image.height, key).toBeGreaterThan(0);
    }
  });

  it("resolves every deep link between articles", () => {
    for (const article of articles) {
      for (const target of helpLinkTargets(article.body)) expect(helpArticle(target), `${article.id} -> ${target}`).toBeDefined();
    }
  });

  // persona-fx-workshop-r2 F5: words, not links. Certifications decide nothing any more; a job needs no check-in.
  it.each(["en", "de"])("does not tell staff that a certification decides who uses a machine (%s)", locale => {
    const rows = helpArticles(locale);
    for (const id of ["space-manager/safety-tests", "booking-manager/resources"]) {
      const article = rows.find(row => row.id === id)!;
      expect(`${article.summary} ${article.keywords} ${article.body}`, id).not.toMatch(/certif|zertifi|training rules|Einweisung/i);
    }
  });

  it("says in German too that a job is sent from anywhere", () => {
    const body = helpArticles("de").find(row => row.id === "member/machine-jobs")!.body;
    expect(body).toContain("Für einen Auftrag musst du nicht eingecheckt sein");
    expect(body).not.toMatch(/aktive Mitglieder, die eingecheckt/);
  });

  // persona-fx-workshop F5: an article behind a retired feature is never shown, so a link to it is a dead end.
  it.each(["en", "de"])("links to no article whose feature is retired (%s)", locale => {
    const retired = helpArticles(locale).filter(article => article.features.some(key => RETIRED_FEATURES.has(key))).map(article => article.id);
    expect(retired).toContain("member/certifications");
    for (const article of helpArticles(locale).filter(row => !retired.includes(row.id))) {
      expect(helpLinkTargets(article.body).filter(target => retired.includes(target)), article.id).toEqual([]);
    }
  });

  it.each(["en", "de"])("tells booking staff what to do when a booked machine is out of order (persona-fx-workshop F6, %s)", locale => {
    const headings = { en: "## A booked machine is out of order", de: "## Eine gebuchte Maschine ist außer Betrieb" };
    expect(helpArticle("booking-manager/analytics-and-upkeep", locale)?.body).toContain(headings[locale as "en" | "de"]);
  });

  it("gives every staff console screen a Help link that resolves", () => {
    for (const tab of STAFF_TAB_KEYS) {
      if (UNMAPPED_TABS.has(tab)) continue;
      expect(STAFF_SCREEN_HELP[tab], tab).toBeDefined();
    }
    for (const [tab, target] of Object.entries(STAFF_SCREEN_HELP)) expect(helpArticle(target), `${tab} -> ${target}`).toBeDefined();
  });

  it("names only real capability keys (or ones a release-2 lane is about to add)", () => {
    const known = new Set(FEATURE_DEFINITIONS.map(feature => feature.key));
    for (const article of articles) {
      for (const key of article.features) expect(known.has(key) || PENDING_LANE_FEATURES.has(key), `${article.id}: ${key}`).toBe(true);
    }
  });

  it("builds deep links for the platform, a central space and the platform session", () => {
    expect(helpHref("member/borrow-tools")).toBe("/help/member/borrow-tools");
    expect(helpHref("member/borrow-tools", { slug: "tinkerspace" })).toBe("/m/tinkerspace/help/member/borrow-tools");
    expect(helpHref("superadmin/platform-dashboard", { platform: true })).toBe("/help/superadmin/platform-dashboard?context=platform");
    expect(helpHref("", { slug: "tinkerspace" })).toBe("/m/tinkerspace/help");
  });

  it("gives the same ways out of a failed move in English and German (backend-B07-r4b)", () => {
    const waysOut = (locale: string, heading: string) => helpArticle("superadmin/tenant-migration", locale)!.body
      .split(`### ${heading}`)[1].split("\n## ")[0].split("\n").filter(line => line.startsWith("- "));
    const german = waysOut("de", "Wenn es nicht klappt");
    expect(german).toHaveLength(waysOut("en", "If it does not work out").length);
    expect(german[0]).toContain("**Abbruchbestätigung signieren**");
    expect(german[1]).toMatch(/Taucht der verlorene Server wieder auf.*archiviere sie dort/);
    expect(german[2]).toContain("**Wieder öffnen**");
  });

  it("falls back to English for a missing translation and skips files without front matter", () => {
    expect(helpArticles("xx").length).toBe(articles.length);
    expect(parseArticle("../../help-content/en/member/x.md", "no front matter")).toBeNull();
    const parsed = parseArticle("../../help-content/fr/member/x.md", "---\ntitle: Bonjour\nfeatures: a.b, c.d\n---\n1. Un");
    expect(parsed?.locale).toBe("fr");
    expect(parsed?.article.features).toEqual(["a.b", "c.d"]);
  });
});
