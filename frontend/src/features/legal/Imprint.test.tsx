import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import type { TenantBootstrap } from "../../lib/api";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { LegalPage } from "./LegalPage";

const { publicAnonymousRequest } = vi.hoisted(() => ({ publicAnonymousRequest: vi.fn() }));
vi.mock("../../lib/api/requests", async original => ({ ...(await original<object>()), publicAnonymousRequest }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined, error: null }) }));
vi.mock("../../lib/tenant", async original => ({ ...(await original<object>()), useTenant: () => ({ mode: "central" }),
  useTenantPath: (space: string) => (part = "") => `/m/${space}/${part}` }));

it("shows a space's imprint at /m/<slug>/imprint (persona-fx-setup F11)", async () => {
  publicAnonymousRequest.mockResolvedValue({ slug: "imprint", markdown: "# Imprint\n\n**Lab**\n\n1 Main Road\n\nhelp@lab.test", source: "default", language: "en", updated_at: null });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/m/lab/imprint"]}>
    <Routes><Route path="/m/:slug/imprint" element={<LegalPage slug="imprint" />} /></Routes></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("1 Main Road")).toBeVisible();
  expect(screen.getByRole("heading", { level: 1, name: "Imprint" })).toBeVisible();
  expect(publicAnonymousRequest).toHaveBeenCalledWith("/discover/legal/imprint/?space=lab");
});

it("links it from the footer only when it has something to show", () => {
  const links = (makerspace: object) => publicPageChrome("lab", "Lab", (part = "") => `/m/lab/${part}`,
    { modules: [], features: [], branding: {}, makerspace } as unknown as TenantBootstrap).footer.links.map(link => link.href);
  expect(links({ imprint: true })).toContain("/m/lab/imprint");
  expect(links({})).not.toContain("/m/lab/imprint");
});
