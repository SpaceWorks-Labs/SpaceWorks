import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import { StructuredApiError } from "./lib/api";
import { TenantProvider } from "./lib/tenant";

// line-web-03-r2 F2 (decision 2101): one App-level gate in single mode. A failed bootstrap shows
// the error with Retry before any route renders, and Retry refetches the bootstrap in place.
const { bootstrapTenant } = vi.hoisted(() => ({ bootstrapTenant: vi.fn() }));
vi.mock("./lib/api", async importOriginal => ({ ...await importOriginal<typeof import("./lib/api")>(), bootstrapTenant }));
vi.mock("./lib/runtimeConfig", async importOriginal => ({ ...await importOriginal<typeof import("./lib/runtimeConfig")>(),
  configuredTenantToken: () => "tenant-token", configuredOriginBootstrap: () => false }));
vi.mock("./lib/branding", () => ({ applyTenantBranding: () => undefined }));
vi.mock("./AppRoutes", () => ({ AppRoutes: ({ mode }: { mode: string }) => <p>Routes for {mode}</p> }));
vi.mock("./features/events/programme/ProgrammeDelight", () => ({ ProgrammeDelight: ({ children }: { children: ReactNode }) => <>{children}</> }));
vi.mock("./features/auth/ReauthenticationDialog", () => ({ ReauthenticationDialog: () => null }));
vi.mock("./features/profile/username/ChooseUsernameGate", () => ({ ChooseUsernameGate: () => null }));

const BOOTSTRAP = { makerspace: { id: 7, slug: "lab", name: "Lab" }, modules: [], features: [],
  public_api: { publishable_key: "pk" }, branding: {} };

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/"]}>
    <TenantProvider><App /></TenantProvider>
  </MemoryRouter></QueryClientProvider>);
}

// Braces: a function returned from beforeEach is run as a cleanup hook, and mockReset returns the mock.
beforeEach(() => { bootstrapTenant.mockReset(); });

it("shows the error with Retry instead of any route when the single-mode bootstrap fails", async () => {
  bootstrapTenant.mockRejectedValue(new Error("Network down"));
  renderApp();
  expect(await screen.findByRole("heading", { name: "Site unavailable" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.queryByText(/Routes for/)).toBeNull();
});

it("refetches the bootstrap on Retry and renders the routes once it resolves", async () => {
  bootstrapTenant.mockRejectedValueOnce(new Error("Network down")).mockResolvedValueOnce(BOOTSTRAP);
  renderApp();
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(bootstrapTenant).toHaveBeenCalledTimes(1);
  expect(retry).not.toHaveAttribute("aria-disabled");
  fireEvent.click(retry);
  expect(await screen.findByText("Routes for single")).toBeInTheDocument();
  expect(bootstrapTenant).toHaveBeenCalledTimes(2);
  expect(bootstrapTenant).toHaveBeenLastCalledWith({ tenant: "tenant-token" });
});

it("says offline in words, not that something broke", async () => {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  bootstrapTenant.mockRejectedValue(new Error("Network down"));
  renderApp();
  expect(await screen.findByRole("heading", { name: "You are offline." })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Site unavailable" })).toBeNull();
  expect(document.querySelector("[data-woku]")).toBeNull();
  vi.restoreAllMocks();
});

// line-web-03-r3 F8: only a 404 says the address is wrong; any other failure asks for a retry.
it("tells a connection failure apart from an unknown address", async () => {
  bootstrapTenant.mockRejectedValue(new Error("Network down"));
  const { unmount } = renderApp();
  expect(await screen.findByText("The site could not be loaded. Check your connection, then try again.")).toBeInTheDocument();
  expect(screen.queryByText(/could not be found/)).toBeNull();
  unmount();
  bootstrapTenant.mockReset().mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  renderApp();
  expect(await screen.findByText("This makerspace address could not be found. Check the link, or ask the person who runs the site.")).toBeInTheDocument();
  expect(screen.queryByText(/Check your connection/)).toBeNull();
});
