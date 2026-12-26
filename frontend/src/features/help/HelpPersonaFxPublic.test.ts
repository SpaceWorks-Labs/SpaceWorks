import { describe, expect, it } from "vitest";
import { helpArticle, loadHelpLocale } from "./helpContent";

await loadHelpLocale("de");

// persona-fx-public r2 F7: help that contradicted the screens, in both languages.
describe("help for guests and visitors matches the screens", () => {
  it.each([
    ["member/book-a-room", "Die Zeiten werden in der Zeitzone deines Geräts angezeigt."],
    ["member/something-broken", "Ausleihende ohne Konto nutzen ihre bestätigte E-Mail-Adresse."],
    ["member/sign-in-and-account", "öffne dann die E-Mail, die wir senden, und bestätige deine Adresse."],
  ])("the German %s no longer says the old sentence", (id, wrong) => {
    const article = helpArticle(id, "de");
    expect(article).toBeDefined();
    expect(article).not.toBe(helpArticle(id)); // the German file, not the English fallback
    expect(article?.body).not.toContain(wrong);
  });

  it("sends a guest without a membership to Your event history, in both languages", () => {
    expect(helpArticle("member/events")?.body).toContain("**Your event history** (`member/events/history`)");
    expect(helpArticle("member/events", "de")?.body).toContain("**Dein Veranstaltungsverlauf** (`member/events/history`)");
  });

  it("explains the neutral bring-a-guest answer (decision 2152)", () => {
    expect(helpArticle("member/guest-passes")?.body).toContain("The answer is the same for every address and gives no reason");
    expect(helpArticle("member/guest-passes")?.body).not.toContain("if they have none, ask staff at the desk");
  });

  it("describes the pay link deadline and the page after paying", () => {
    const body = helpArticle("member/pay-what-you-owe")?.body ?? "";
    expect(body).toContain("**Pay by** deadline");
    expect(body).toContain("the amount paid, a reference and a button back to the space");
  });
});
