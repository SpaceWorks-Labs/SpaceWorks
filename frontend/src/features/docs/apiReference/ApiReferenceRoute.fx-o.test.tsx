import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ApiReferenceRoute } from "./ApiReferenceRoute";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const styles = readFileSync(resolve(__dirname, "../docs.css"), "utf8");

vi.mock("virtual:spaceworks-api-tags", async () => {
  const { buildApiReference } = await import("./apiReferenceModel");
  const { fixtureSpec } = await import("./__tests__/apiFixture");
  const built = buildApiReference(fixtureSpec);
  return { tags: built.tags, version: built.version,
    loaders: Object.fromEntries(built.tags.map(tag => [tag.slug, () => Promise.resolve({ default: built.payloads[tag.slug] })])) };
});

it("uses the configured API host for examples even when the browser has another origin", async () => {
  vi.stubGlobal("__TENANT__", { apiUrl: "https://api.example.org/edge/api" });
  try {
    render(<MemoryRouter><ApiReferenceRoute tag="loans" /></MemoryRouter>);
    expect(await screen.findByText(/curl -X GET 'https:\/\/api\.example\.org\/edge\/api\//)).toBeInTheDocument();
  } finally { vi.unstubAllGlobals(); }
});

it("keeps docs controls at the target floor and restores the palette focus ring", () => {
  for (const selector of [".sw-doc-copy, .sw-doc-tab", ".sw-doc-diagram-enlarge", ".sw-doc-dialog-close", ".sw-doc-anchor"]) {
    const declaration = styles.split(selector + " {")[1]?.split("}")[0];
    expect(declaration).toMatch(/min-height:\s*44px/);
  }
  expect(styles).toMatch(/\.sw-doc-palette-input:focus-within\s*\{\s*outline:\s*2px solid rgb\(var\(--color-focus\)\)/);
});
