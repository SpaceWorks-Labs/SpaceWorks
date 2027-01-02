import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { HostingInvitePage } from "./HostingInvitePage";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));

afterEach(() => { window.history.replaceState(null, "", "/"); });

it("shows the invitation expiry from the preview using the shared date formatter", async () => {
  const expires_at = "2027-01-15T12:00:00Z";
  vi.mocked(publicV1Request).mockResolvedValue({ expires_at, inviter_name: "Harbour Works", join_organization_name: null,
    space_name: "", applicant_email: "mira@example.test", invite_note: "" });
  window.history.replaceState(null, "", "/hosting/invite#token=test-invitation");
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <HostingInvitePage />
  </MemoryRouter></QueryClientProvider>);

  expect(await screen.findByText(`This invitation expires on ${formatDate(expires_at)}.`)).toBeInTheDocument();
});
