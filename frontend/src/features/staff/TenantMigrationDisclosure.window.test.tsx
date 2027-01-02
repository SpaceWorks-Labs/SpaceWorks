import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { TenantMigrationDisclosure } from "./TenantMigrationDisclosure";

const mocks = vi.hoisted(() => ({ staffRequest: vi.fn(), getPiiAccess: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: mocks.staffRequest }));
vi.mock("../../lib/api/piiAccess", async original => ({ ...(await original<object>()), getPiiAccess: mocks.getPiiAccess }));

beforeEach(() => {
  mocks.staffRequest.mockReset().mockImplementation((path: string) => Promise.resolve(
    path.endsWith("/disclosure-closure") ? { digest: "a", identities: [] } : []));
});

const REASON = "Open personal data access for this space first. The button is at the top of this page.";

async function review() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <TenantMigrationDisclosure makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("checkbox", { name: /I reviewed every person/i }));
  return screen.getByRole("button", { name: "Approve exact closure" });
}

it("names the missing personal data access before the list can be approved", async () => {
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: false });
  const approve = await review();
  expect(await screen.findByText(REASON)).toBeInTheDocument();
  expect(approve).toBeDisabled();
});

it("lets the list be approved once the access is open", async () => {
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: true });
  const approve = await review();
  await waitFor(() => expect(approve).toBeEnabled());
  expect(screen.queryByText(REASON)).not.toBeInTheDocument();
});

it("keeps the people hidden while the access check has failed, and checks again on request", async () => {
  mocks.staffRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("/disclosure-closure")
    ? { digest: "a", identities: [{ id: 1, username: "asha", display_name: "Asha", first_name: "", last_name: "",
        email: "asha@example.test", phone: "", date_joined: "2026-01-01T00:00:00Z" }] } : []));
  mocks.getPiiAccess.mockRejectedValueOnce(new Error("down"))
    .mockResolvedValue({ viewer_is_superadmin: true, pii_visible: true });
  const approve = await review();
  const again = await screen.findByRole("button", { name: "Retry" });
  expect(approve).toBeDisabled();
  expect(screen.queryByText("asha@example.test", { exact: false })).not.toBeInTheDocument();
  fireEvent.click(again);
  expect(await screen.findByText("asha@example.test", { exact: false })).toBeInTheDocument();
  await waitFor(() => expect(approve).toBeEnabled());
});
