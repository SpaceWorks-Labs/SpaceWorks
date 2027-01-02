import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const reload = vi.fn();
const originalLocation = window.location;

/** A fresh page load, as main.tsx does it: the module reads storage once, then the start language is loaded. */
async function load() {
  vi.resetModules();
  const page = await import("./i18n");
  await page.startLocale();
  return page;
}
// Vitest compiles the catalogue on its first load, which takes seconds on a busy machine.
const LOADED = { timeout: 10_000 };
const reloads = (times: number) => vi.waitFor(() => expect(reload).toHaveBeenCalledTimes(times), LOADED);

beforeEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
  reload.mockReset();
  vi.stubEnv("MODE", "production");
  Object.defineProperty(window, "location", { configurable: true, value: { href: originalLocation.href, search: "", reload } });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  Object.defineProperty(window, "location", { configurable: true, value: originalLocation });
});

describe("a change of language reloads the page, but never for ever (screens-07 r2 F10)", () => {
  it("reloads once when the new language is stored, and the next load starts in it", async () => {
    const first = await load();
    first.setMakerspaceLocale("de");
    await reloads(1);
    const second = await load();
    expect(second.i18n.locale).toBe("de");
    second.setMakerspaceLocale("de");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("stays on the page in the new language when the browser refuses storage", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
    const page = await load();
    page.setMakerspaceLocale("de");
    await vi.waitFor(() => expect(page.i18n.locale).toBe("de"), LOADED);
    expect(reload).not.toHaveBeenCalled();
    expect(page.activeLocale()).toBe("de");
    expect(document.documentElement.lang).toBe("de");
    await page.setExplicitLocale("en");
    await page.setExplicitLocale("de");
    expect(reload).not.toHaveBeenCalled();
  });

  it("keeps the account's language when the space's default answers first", async () => {
    const first = await load();
    first.setMakerspaceLocale("en");
    first.setUserLocale("de");
    await reloads(1);
    const second = await load();
    second.setMakerspaceLocale("en");
    expect(second.i18n.locale).toBe("de");
    second.setUserLocale("de");
    expect(reload).toHaveBeenCalledTimes(1);
    second.setUserLocale(null); // signed out: back to the space's default
    expect(second.activeLocale()).toBe("en");
  });

  it("does not reload again and again when two answers keep disagreeing", async () => {
    for (let round = 0; round < 4; round += 1) {
      const page = await load();
      page.setUserLocale("de");
      await vi.waitFor(() => expect(page.activeLocale()).toBe("de"), LOADED);
      page.setUserLocale("en");
    }
    expect(reload.mock.calls.length).toBeLessThanOrEqual(1);
  });

  it("follows a person's own choice at once, each time", async () => {
    await (await load()).setExplicitLocale("de");
    await (await load()).setExplicitLocale("en");
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
