import { describe, expect, it } from "vitest";
import { activeLocale } from "./i18n";

describe("document language", () => {
  it("sets <html lang dir> from the active locale when the runtime loads", () => {
    expect(document.documentElement.lang).toBe(activeLocale());
    expect(document.documentElement.dir).toBe("ltr");
  });
});
