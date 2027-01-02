import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { LegalLinks } from "./LegalLinks";
import { LegalMarkdown, splitTitle } from "./LegalMarkdown";
import { legalTitle } from "./legalApi";

describe("splitTitle", () => {
  it("lifts a leading heading off the body so the page shows one title", () => {
    expect(splitTitle("# Privacy notice\n\nWe keep little.")).toEqual({ title: "Privacy notice", body: "We keep little." });
  });

  it("leaves a body without a leading heading untouched", () => {
    const text = "Intro first\n\n# Later heading";
    expect(splitTitle(text)).toEqual({ title: null, body: text });
  });
});

describe("LegalMarkdown", () => {
  const view = (body: string) => render(<MemoryRouter><LegalMarkdown body={body} /></MemoryRouter>);

  it("keeps site paths in the app and opens other links in a new tab", () => {
    view("[Contact](/contact) and [Regulator](https://example.org/rules)");
    const inApp = screen.getByRole("link", { name: "Contact" });
    expect(inApp).toHaveAttribute("href", "/contact");
    expect(inApp).not.toHaveAttribute("target");
    const external = screen.getByRole("link", { name: /Regulator/ });
    expect(external).toHaveAttribute("target", "_blank");
    expect(external).toHaveAttribute("rel", "noreferrer noopener");
    expect(screen.getByText("(opens in a new tab)")).toBeInTheDocument();
  });

  it("treats a protocol-relative address as external, not as a site path", () => {
    view("[Sneaky](//evil.example/x)");
    expect(screen.getByRole("link", { name: /Sneaky/ })).toHaveAttribute("target", "_blank");
  });

  it("drops raw HTML and never loads an image from a third party", () => {
    const { container } = view("<script>alert(1)</script>\n\n![Our logo](https://tracker.example/p.png)\n\nPlain text");
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("Our logo")).toBeVisible();
    expect(screen.getByText("Plain text")).toBeVisible();
  });

  it("demotes headings to h2 or below and wraps a table in a focusable region", () => {
    view("# Top\n\n### Sub\n\n| a | b |\n|---|---|\n| 1 | 2 |");
    expect(screen.getByRole("heading", { level: 2, name: "Top" })).toBeVisible();
    expect(screen.getByRole("heading", { level: 3, name: "Sub" })).toBeVisible();
    expect(screen.getByRole("region", { name: "Table" })).toHaveAttribute("tabindex", "0");
  });
});

describe("LegalLinks and legalTitle", () => {
  it("links the operator's pages outside a space and the space's own pages inside one", () => {
    const { rerender } = render(<MemoryRouter><LegalLinks /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    rerender(<MemoryRouter><LegalLinks space="tinkerspace" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/m/tinkerspace/privacy");
    expect(screen.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/m/tinkerspace/terms");
  });

  it("titles each page", () => {
    expect(legalTitle("privacy")).toBe("Privacy policy");
    expect(legalTitle("terms")).toBe("Terms of use");
  });
});
