import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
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

it("says how long the space is paused before the export copies it", async () => {
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: true });
  mocks.staffRequest.mockImplementation((path: string) => Promise.resolve(
    path === "/admin/platform/backup-schedule" ? { spaces: [], upload_pause_minutes: 0, move_pause_minutes: 1 } : []));
  show();
  expect(await screen.findByText(/nobody can save changes for about 1 minute,/)).toBeInTheDocument();
});

it("a refused list of people says to approve again and reads the approvals again", async () => {
  const refusal = "The list of people changed after approval. Review it and approve it again, then export.";
  mocks.getPiiAccess.mockResolvedValue({ viewer_is_superadmin: true, pii_visible: true });
  mocks.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "POST") return Promise.reject(new StructuredApiError(409, { detail: refusal, code: "closure_changed" }));
    return Promise.resolve(path.endsWith("/disclosure-approvals")
      ? [{ id: "ap1", closure_digest: "a", revoked_at: null, approved_at: "2026-12-01T00:00:00Z", approved_count: 1, identity_count: 1 }] : []);
  });
  show();
  const reads = () => mocks.staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith("/disclosure-approvals") && !init).length;
  await waitFor(() => expect(reads()).toBe(1));
  fireEvent.change(screen.getByLabelText(/encryption key|recipient/i), { target: { value: "age1target" } });
  const button = screen.getByRole("button", { name: /Create encrypted migration export/ });
  await waitFor(() => expect(button).not.toHaveAttribute("aria-disabled", "true"));
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent(refusal);
  await waitFor(() => expect(reads()).toBe(2));
});
