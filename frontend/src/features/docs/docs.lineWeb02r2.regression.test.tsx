import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { DocsSearchPalette } from "./DocsSearchPalette";
import { DocsSidebar } from "./DocsSidebar";
import { MermaidDiagram } from "./MermaidDiagram";
import type { DocEntry, DocsSearchHit } from "./docsTypes";

const hits: DocsSearchHit[] = ["one", "two", "three"].map((id) => ({ id, kind: "page", title: `Page ${id}`, context: "Guide", href: `/docs/${id}` }));
vi.mock("./docsIndex", async (original) => ({ ...(await original<typeof import("./docsIndex")>()), searchDocs: () => hits }));
vi.mock("mermaid", () => ({ default: { initialize: vi.fn(), render: vi.fn(async () => ({ svg: '<svg viewBox="0 0 100 50"><g/></svg>' })) } }));

const scrollIntoView = vi.fn();
beforeEach(() => { scrollIntoView.mockReset(); Element.prototype.scrollIntoView = scrollIntoView; });

it("P2-F9 scrolls the highlighted search result into view and keeps the index inside the results", () => {
  render(<MemoryRouter><DocsSearchPalette open initialQuery="page" onClose={() => undefined} /></MemoryRouter>);
  const box = screen.getByRole("combobox");
  for (let n = 0; n < 6; n += 1) fireEvent.keyDown(box, { key: "ArrowDown" });
  const options = screen.getAllByRole("option");
  expect(options).toHaveLength(3);
  expect(options[2]).toHaveAttribute("aria-selected", "true");
  expect(box.getAttribute("aria-activedescendant")).toBe(options[2].id);
  expect(scrollIntoView.mock.contexts.at(-1)).toBe(options[2]);
  for (let n = 0; n < 6; n += 1) fireEvent.keyDown(box, { key: "ArrowUp" });
  expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
  expect(scrollIntoView.mock.contexts.at(-1)).toBe(options[0]);
});

it("P2-F13 gives a drawn Mermaid diagram its source as text", async () => {
  const code = "flowchart TD; Request-->Approve";
  render(<MermaidDiagram code={code} />);
  await screen.findByRole("img", { name: "Diagram" });
  const summary = screen.getByText("Diagram source");
  expect(summary.closest("details")).toHaveTextContent(code);
});

it("P2-F20 gives two sidebars on one page distinct disclosure ids", () => {
  const source: DocEntry[] = [{ id: "start", title: "Start", group: "Guide", order: 1, summary: "", headings: [], body: "", source: "start.md" } as unknown as DocEntry];
  const { container } = render(<MemoryRouter><DocsSidebar currentId="start" source={source} /><DocsSidebar currentId="start" source={source} /></MemoryRouter>);
  const controls = [...container.querySelectorAll("button[aria-controls]")].map((node) => node.getAttribute("aria-controls"));
  expect(controls.length).toBeGreaterThanOrEqual(4);
  expect(new Set(controls).size).toBe(controls.length);
  const ids = [...container.querySelectorAll("[id]")].map((node) => node.id);
  expect(new Set(ids).size).toBe(ids.length);
});
