import { render, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../test/announcer";
import { DocArticle } from "./DocArticle";
import { allDocs } from "./docsIndex";

// The page body never arrives, so the loading state stays on screen.
vi.mock("virtual:spaceworks-docs-pages", () => ({ loaders: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
beforeAll(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  Element.prototype.scrollIntoView = vi.fn();
});

// aud-a11y-r2 F11: an aria-label alone is not spoken text, so the announcer had nothing to say while a page loads.
it("says Loading page while the article body loads", async () => {
  render(<StrictMode><LiveAnnouncer><MemoryRouter><DocArticle entry={allDocs[0]} /></MemoryRouter></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  await waitFor(() => expect(log.said).toEqual(["Loading page"]));
});
