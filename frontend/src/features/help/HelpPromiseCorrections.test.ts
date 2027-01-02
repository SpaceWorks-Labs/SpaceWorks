import { describe, expect, it } from "vitest";
import { TAB_LABELS } from "../staff/staffTabLabels";
import { helpArticle } from "./helpContent";

describe("Help for borrowing and machine access", () => {
  it("documents the required email-code step for spaces that use contact details", () => {
    const article = helpArticle("member/borrow-tools");
    expect(article?.body).toContain("Press **Email me a code** and enter it in **Email code**.");
    expect(article?.body).toContain("A space without member accounts uses the contact-details steps above.");
  });

  it("sends the desk to the page by the name in the menu", () => {
    const body = helpArticle("handover/job-handover")?.body;
    expect(body).toContain(`Open **${TAB_LABELS.handover}**`);
    expect(body).not.toContain("**Job handover**");
  });

  it.each([
    ["member/certifications", "member/machine-access"],
    ["machine-manager/certifications", "machine-manager/machine-access"],
  ])("points readers of %s to the current guide", (previous, current) => {
    expect(helpArticle(previous)?.body).toContain(`](help:${current})`);
    expect(helpArticle(current)).toBeDefined();
  });
});
