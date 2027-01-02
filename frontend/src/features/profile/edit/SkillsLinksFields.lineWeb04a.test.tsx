/** line-web-04a P2-F7: a links error describes the links group, as a skills error does. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ProfileDraft } from "./profileDraft";
import { SkillsLinksFields } from "./SkillsLinksFields";

vi.mock("./SectionToggle", () => ({ SectionToggle: () => null }));

it("ties the links error to the links group", () => {
  const draft = { domains: "", skills: [], links: [{ kind: "Website", url: "http://x" }], interests: "", languages: "" } as unknown as ProfileDraft;
  render(<QueryClientProvider client={new QueryClient()}>
    <SkillsLinksFields draft={draft} onChange={() => undefined} errorFor={field => field === "links" ? "Use https links." : undefined} />
  </QueryClientProvider>);
  expect(screen.getByRole("group", { name: "Profile links" })).toHaveAccessibleDescription("Use https links.");
});
