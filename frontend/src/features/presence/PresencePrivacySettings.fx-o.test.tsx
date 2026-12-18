import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PresencePrivacySettings } from "./PresencePrivacySettings";

vi.mock("../../lib/tenant", async original => ({
  ...await original<typeof import("../../lib/tenant")>(), useOptionalTenant: () => ({ mode: "single" }),
}));
vi.mock("./api", async original => ({
  ...await original<typeof import("./api")>(),
  presenceApi: { privacy: vi.fn().mockResolvedValue({ show_names: false }), savePrivacy: vi.fn() },
}));

it("shows the single-tenant TV address in presence settings", () => {
  render(<QueryClientProvider client={new QueryClient()}><PresencePrivacySettings makerspaceId={4} slug="lab" /></QueryClientProvider>);
  expect(screen.getByText(/screen at \/now/)).toBeVisible();
});
