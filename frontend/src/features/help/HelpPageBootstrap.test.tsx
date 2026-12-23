import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { HelpPage } from "./HelpPage";

const { bootstrapTenant } = vi.hoisted(() => ({ bootstrapTenant: vi.fn() }));

vi.mock("../../lib/api", async () => ({
  ...await vi.importActual("../../lib/api"),
  bootstrapTenant,
  refreshAccessToken: async () => false,
}));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central" }), useOptionalTenant: () => ({ mode: "central" }) }));
vi.mock("../NotFoundPage", () => ({ NotFoundPage: () => <h1>Page not found</h1> }));

const space = {
  makerspace: { slug: "tinkerspace", name: "Tinkerspace" },
  branding: {},
  modules: ["request_workflow"],
  features: ["platform.help_centre"],
};

function openHelp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={["/m/tinkerspace/help/member/borrow-tools"]}>
      <Routes><Route path="/m/:slug/help/:sectionId/:articleSlug" element={<HelpPage />} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>);
}

describe("loading a space's Help guide", () => {
  beforeEach(() => {
    bootstrapTenant.mockReset();
  });

  it.each([
    ["network failure", new TypeError("Failed to fetch"), "Couldn't load this space. Try again."],
    ["503 without a code", new StructuredApiError(503, {}), "Couldn't load this space. Try again."],
    ["429 ip_blocked", new StructuredApiError(429, { code: "ip_blocked" }), "Please slow down. Too many requests were made; wait a moment and retry."],
  ])("shows Retry for %s and reopens the original article", async (_, error, message) => {
    bootstrapTenant.mockRejectedValueOnce(error).mockResolvedValueOnce(space);
    openHelp();

    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Borrow tools from Inventory" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Borrow tools from Inventory" })).toBeVisible();
    expect(bootstrapTenant.mock.calls).toEqual([[{ slug: "tinkerspace" }], [{ slug: "tinkerspace" }]]);
  });

  it.each([
    ["404 without a code", new StructuredApiError(404, {})],
    ["404 space_paused", new StructuredApiError(404, { code: "space_paused" })],
  ])("keeps the page-not-found behavior for %s", async (_, error) => {
    bootstrapTenant.mockRejectedValueOnce(error);
    openHelp();

    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Borrow tools from Inventory" })).not.toBeInTheDocument();
  });

  it("keeps the guide hidden when a retry finds Help switched off", async () => {
    bootstrapTenant.mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce({ ...space, features: [] });
    openHelp();

    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Borrow tools from Inventory" })).not.toBeInTheDocument();
  });
});
