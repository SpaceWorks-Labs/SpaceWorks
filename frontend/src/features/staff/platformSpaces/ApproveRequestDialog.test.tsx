import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ApproveRequestDialog } from "./ApproveRequestDialog";
import type { HostingRequestRow } from "./onboardingApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));

it("defaults to the applicant's choice to join, omitting both owner overrides", async () => {
  const request: HostingRequestRow = {
    id: 4, status: "submitted", source: "invited", space_name: "Harbour Works", proposed_slug: "harbour",
    location: "Kochi", expected_members: null, applicant_name: "Mira", applicant_email: "mira@example.com",
    applicant_phone: "", space_website_url: "", description: "A waterfront workshop.", organization_choice: "join",
    new_organization_name: "", inviter_summary: "Harbour Collective", created_at: "2026-11-01T00:00:00Z",
    verified_at: null, decided_at: null, changes_note: "", created_makerspace: null,
  };
  staffRequest.mockResolvedValue({ makerspace: { name: request.space_name }, invitation: "sent" });
  render(<QueryClientProvider client={new QueryClient()}>
    <ApproveRequestDialog request={request} onClose={vi.fn()} />
  </QueryClientProvider>);

  expect(screen.getByRole("radio", { name: /As the applicant asked.*Join the inviting organization/ })).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(1));
  const [path, init, context] = staffRequest.mock.calls[0];
  expect(path).toBe("/admin/platform/hosting-requests/4/approve");
  expect(context).toBe("platform");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body)).toEqual({ name: "Harbour Works", slug: "harbour", invite_manager: true });
});
