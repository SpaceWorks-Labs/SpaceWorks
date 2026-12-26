/** Decision 2372: a page loads the one catalogue it needs before the app, and is never blank without it. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const PO = "../locales/de/messages.po";
const EXPLICIT = "spaceworks.locale";
const german = vi.fn();

/** A page load. `catalogue` is what the server has for German. */
async function page(catalogue: () => unknown = () => ({ messages: { "Search table": "Tabelle durchsuchen" } })) {
  vi.resetModules();
  vi.doMock(PO, () => { german(); return catalogue() as Record<string, unknown>; });
  return import("./i18n");
}
const missing = () => { throw new TypeError("Failed to fetch dynamically imported module"); };
const label = (i18n: { _: (message: { id: string; message: string }) => string }) => i18n._({ id: "Search table", message: "Search table" });

beforeEach(() => { localStorage.clear(); sessionStorage.clear(); german.mockClear(); });
afterEach(() => { vi.doUnmock(PO); vi.useRealTimers(); localStorage.clear(); });

describe("the start language", () => {
  it("loads no catalogue for an English page", async () => {
    const { i18n, startLocale } = await page();
    await startLocale();
    expect(label(i18n)).toBe("Search table");
    expect(german).not.toHaveBeenCalled();
  });

  it("is German, texts and html lang, before the app is imported", async () => {
    localStorage.setItem(EXPLICIT, "de");
    const { i18n, startLocale, localeHeaders } = await page();
    await startLocale();
    expect(label(i18n)).toBe("Tabelle durchsuchen"); // What a label fixed at module load reads.
    expect(document.documentElement.lang).toBe("de");
    expect(localeHeaders()["Accept-Language"]).toBe("de");
  });

  it("falls back to English when the catalogue is gone, and asks for it again on the next load", async () => {
    localStorage.setItem(EXPLICIT, "de");
    const broken = await page(missing);
    await broken.startLocale();
    broken.setUserLocale("de"); // The account says the same; that does not try, or reload, again.
    expect(label(broken.i18n)).toBe("Search table");
    expect([broken.activeLocale(), document.documentElement.lang, broken.localeHeaders()["Accept-Language"]]).toEqual(["en", "en", "en"]);

    const next = await page();
    await next.startLocale();
    expect(next.activeLocale()).toBe("de");
  });

  it("does not wait for ever for a catalogue that never arrives", async () => {
    localStorage.setItem(EXPLICIT, "de");
    const slow = await page(() => new Promise(() => undefined));
    vi.useFakeTimers();
    const started = slow.startLocale();
    await vi.advanceTimersByTimeAsync(15_000);
    await started;
    expect(slow.activeLocale()).toBe("en");
  });
});

describe("a choice of language", () => {
  it("has the texts before the page changes", async () => {
    const { activeLocale, i18n, onLocaleChange, setExplicitLocale, startLocale } = await page();
    await startLocale();
    const seen: string[] = [];
    onLocaleChange(() => seen.push(label(i18n)));
    const chosen = setExplicitLocale("de");
    expect(activeLocale()).toBe("en");
    expect(await chosen).toBe(true);
    expect(seen).toEqual(["Tabelle durchsuchen"]);
  });

  it("changes nothing when the texts cannot be loaded", async () => {
    const { activeLocale, setExplicitLocale, startLocale } = await page(missing);
    await startLocale();
    expect(await setExplicitLocale("de")).toBe(false);
    expect([activeLocale(), localStorage.getItem(EXPLICIT), document.documentElement.lang]).toEqual(["en", null, "en"]);
  });

  it("follows the newest of two quick choices", async () => {
    const { activeLocale, setExplicitLocale, startLocale } = await page();
    await startLocale();
    const first = setExplicitLocale("de");
    await setExplicitLocale("en");
    await first;
    expect(activeLocale()).toBe("en");
  });
});
