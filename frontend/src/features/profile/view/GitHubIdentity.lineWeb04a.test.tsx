/** line-web-04a P2-F2: the verified GitHub badge uses the configured `line` border colour. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import tailwindConfig from "../../../../tailwind.config";
import { GitHubIdentity } from "./GitHubIdentity";

it("borders the verified badge with a colour token the theme defines", () => {
  render(<GitHubIdentity username="octocat" verified />);
  const colours = Object.keys((tailwindConfig.theme?.extend as { colors: Record<string, unknown> }).colors);
  const borderTokens = [...screen.getByTestId("github-badge").classList].filter(name => /^border-[a-z]/.test(name)).map(name => name.slice("border-".length));
  expect(borderTokens.length).toBeGreaterThan(0);
  for (const token of borderTokens) expect(colours).toContain(token);
});
