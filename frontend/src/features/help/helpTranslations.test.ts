import { beforeEach, expect, it, vi } from "vitest";

const DE = "../../help-content/de/member/borrow-tools.md";
const file = "---\ntitle: Werkzeug ausleihen\n---\nText";
beforeEach(() => { vi.resetModules(); vi.doUnmock("./helpArticles.de"); });

it("downloads the German articles only when they are asked for", async () => {
  const loaded = vi.fn();
  vi.doMock("./helpArticles.de", () => { loaded(); return { default: { [DE]: file } }; });
  const help = await import("./helpContent");
  await help.loadHelpLocale("en");
  await help.loadHelpLocale("fr"); // no translation exists
  expect(loaded).not.toHaveBeenCalled();
  expect(help.helpLocalePending("de")).toBe(true);
  await help.loadHelpLocale("de");
  expect(help.helpLocalePending("de")).toBe(false);
  expect(help.helpArticle("member/borrow-tools", "de")?.title).toBe("Werkzeug ausleihen");
  expect(help.helpArticle("member/borrow-tools")?.title).not.toBe("Werkzeug ausleihen");
});

it("stays English when the translation cannot be loaded, and may ask again", async () => {
  vi.doMock("./helpArticles.de", () => { throw new TypeError("Failed to fetch dynamically imported module"); });
  const help = await import("./helpContent");
  await expect(help.loadHelpLocale("de")).resolves.toBeUndefined();
  expect(help.helpArticle("member/borrow-tools", "de")).toBe(help.helpArticle("member/borrow-tools"));
  expect(help.helpLocalePending("de")).toBe(true);
});
