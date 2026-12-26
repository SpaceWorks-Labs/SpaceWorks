/** The page entry never leaves a blank page (decision 2372). */
import { afterEach, expect, it, vi } from "vitest";

afterEach(() => { vi.doUnmock("./startApp"); vi.restoreAllMocks(); document.body.innerHTML = ""; });

it("starts the app once the language is active", async () => {
  const order: string[] = [];
  vi.resetModules();
  vi.doMock("./lib/i18n", async (original) => ({ ...await original<object>(), startLocale: async () => { await Promise.resolve(); order.push("language"); } }));
  vi.doMock("./startApp", () => { order.push("app"); return {}; });
  await import("./main");
  await vi.waitFor(() => expect(order).toEqual(["language", "app"]));
  vi.doUnmock("./lib/i18n");
});

it("says so, with a way to reload, when the app's files cannot be loaded", async () => {
  document.body.innerHTML = '<div id="root"></div><div id="sw-splash"></div>';
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  vi.resetModules();
  vi.doMock("./startApp", () => { throw new TypeError("Failed to fetch dynamically imported module"); });
  await import("./main");
  await vi.waitFor(() => expect(document.querySelector('[role="alert"]')?.textContent).toContain("could not be loaded"));
  expect(document.querySelector("#root button")?.textContent).toBe("Reload");
  expect(document.getElementById("sw-splash")).toBeNull();
});
