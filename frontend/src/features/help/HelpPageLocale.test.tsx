import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "../../lib/i18n";
import { HelpPage } from "./HelpPage";

vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central" }), useOptionalTenant: () => ({ mode: "central" }) }));
vi.mock("./useHelpReader", async () => {
  const { ANONYMOUS_READER } = await import("./helpAudience");
  return { useHelpReader: () => ({ reader: ANONYMOUS_READER, loading: false }) };
});
vi.mock("../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => ({ data: {
    makerspace: { slug: "tinkerspace", name: "Tinkerspace" }, branding: {},
    modules: ["request_workflow"], features: ["platform.help_centre"],
  }, isLoading: false, isError: false }),
}));
vi.mock("./helpContent", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./helpContent")>();
  return { ...actual, helpArticle: (id: string, locale?: string) => {
    const article = actual.helpArticle(id, locale);
    if (locale !== "fr" || !article) return article;
    if (id === "member/borrow-tools") return { ...article, title: "Emprunter un outil" };
    if (id === "member/book-a-room") return { ...article, title: "Réserver une salle", modules: [] };
    return article;
  } };
});

function open(path: string) {
  const client = new QueryClient();
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/m/:slug/help/:sectionId" element={<HelpPage />} />
    <Route path="/m/:slug/help/:sectionId/:articleSlug" element={<HelpPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

describe("Help in the active language", () => {
  let previousLocale: string;
  beforeEach(() => {
    previousLocale = i18n.locale;
    i18n.loadAndActivate({ locale: "fr", messages: {} });
  });
  afterEach(() => i18n.activate(previousLocale));

  it("shows translated links and keeps English articles where a translation is missing", () => {
    open("/m/tinkerspace/help/member");
    expect(screen.getByRole("link", { name: /^Emprunter un outil\b/ })).toHaveAttribute("href", "/m/tinkerspace/help/member/borrow-tools");
    expect(screen.getByRole("link", { name: /^Getting started with Space Works\b/ })).toBeVisible();
    fireEvent.change(screen.getByLabelText("Search the guide"), { target: { value: "Emprunter" } });
    const results = screen.getByRole("list", { name: "Search results" });
    expect(within(results).getByRole("link", { name: /^Emprunter un outil\b/ })).toBeVisible();
  });

  it("renders the same translation from a direct article link", () => {
    open("/m/tinkerspace/help/member/borrow-tools");
    expect(screen.getByRole("heading", { level: 1, name: "Emprunter un outil" })).toBeVisible();
  });

  it("uses the canonical article's module gate even if the translation omits it", () => {
    open("/m/tinkerspace/help/member/book-a-room");
    expect(screen.getByText(/feature this space has not switched on/)).toBeVisible();
    expect(screen.queryByRole("heading", { level: 1, name: "Réserver une salle" })).toBeNull();
  });
});
