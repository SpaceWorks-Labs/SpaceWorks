import { describe, expect, it } from "vitest";
import { helpArticle } from "./helpContent";

describe("Help for borrowing and machine access", () => {
  it("documents the required email-code step for spaces that use contact details", () => {
    const article = helpArticle("member/borrow-tools");
    expect(article?.body).toContain("Press **Email me a code** and enter it in **Email code**.");
    expect(article?.body).toContain("A space without member accounts uses the contact-details steps above.");
  });

  it.each([
    ["member/certifications", "member/machine-access"],
    ["machine-manager/certifications", "machine-manager/machine-access"],
  ])("points readers of %s to the current guide", (previous, current) => {
    expect(helpArticle(previous)?.body).toContain(`](help:${current})`);
    expect(helpArticle(current)).toBeDefined();
  });
});
