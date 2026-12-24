import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { TenantMigrationExports } from "./TenantMigrationExports";

const mocks = vi.hoisted(() => ({ staffRequest: vi.fn(), getPiiAccess: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: mocks.staffRequest }));
vi.mock("../../lib/api/piiAccess", async original => ({ ...(await original<object>()), getPiiAccess: mocks.getPiiAccess }));

beforeEach(() => { mocks.staffRequest.mockReset().mockResolvedValue([]); });

function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <TenantMigrationExports makerspaceId={7} tenantName="Forge" closureDigest="a" pairings={[]} /></QueryClientProvider>);
}

const REASON = "Open personal data access for this space first. The button is at the top of this page.";

it("says that the export needs personal data access and where to open it", async () => {
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: false });
  show();
  expect(await screen.findByText(REASON)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Create encrypted migration export/ })).toHaveAttribute("aria-disabled", "true");
});

it("asks for the next missing thing once the window is open", async () => {
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: true });
  show();
  expect(await screen.findByText("Approve the current list first.")).toBeInTheDocument();
  expect(screen.queryByText(REASON)).not.toBeInTheDocument();
});
