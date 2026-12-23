import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { HostingResubmitFlow } from "./HostingResubmitFlow";
import type { HostingRequestDetails } from "./hostingApi";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));
beforeEach(() => { vi.mocked(publicV1Request).mockReset(); });

function show(kind: "makerspace" | "organization") {
  const request: HostingRequestDetails = { status: "changes_requested", space_name: "Old name", created_at: "2026-10-01T00:00:00Z",
    verified_at: null, decided_at: null, rejection_reason: null, changes_note: "Add opening hours", editable: true,
    location: "Kochi", description: "A community workshop for everyone.", revisions: [], space_website_url: "",
    proposed_slug: "old-name", new_organization_name: "Original collective", requested_kind: kind };
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <HostingResubmitFlow token="tok" onDone={() => {}} request={request} />
  </MemoryRouter></QueryClientProvider>);
}

it("validates the slug and reviews and resubmits both editable names", async () => {
  vi.mocked(publicV1Request).mockResolvedValue({ status: "submitted", space_name: "New name" });
  show("makerspace");
  expect(screen.getByText("Add opening hours")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Makerspace name"), { target: { value: "New name" } });
  const slug = screen.getByLabelText("Suggested web address (optional)");
  const owner = screen.getByLabelText("Organization name (optional)");
  expect(slug).toHaveValue("old-name");
  expect(owner).toHaveValue("Original collective");
  fireEvent.change(slug, { target: { value: "New--name" } });
  // ActionControl keeps a blocked action focusable (aria-disabled) and names the reason.
  const review = screen.getByRole("button", { name: "Review changes" });
  expect(review).toHaveAttribute("aria-disabled", "true");
  expect(review).toHaveAccessibleDescription("Lowercase letters, numbers and hyphens, like north-lab.");
  fireEvent.click(review);
  expect(screen.queryByRole("button", { name: "Send for review" })).toBeNull();
  fireEvent.change(slug, { target: { value: "new-name" } });
  fireEvent.change(owner, { target: { value: "New collective" } });
  expect(screen.getByRole("button", { name: "Review changes" })).not.toHaveAttribute("aria-disabled");
  fireEvent.click(screen.getByRole("button", { name: "Review changes" }));
  expect(screen.getByText("New name")).toBeVisible();
  expect(screen.getByText("new-name")).toBeVisible();
  expect(screen.getByText("New collective")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Send for review" }));
  await waitFor(() => expect(publicV1Request).toHaveBeenCalled());
  const [path, options] = vi.mocked(publicV1Request).mock.calls[0];
  expect(path).toBe("/public/hosting/requests/resubmit");
  expect(JSON.parse(String(options?.body))).toMatchObject({ token: "tok", space_name: "New name", location: "Kochi",
    proposed_slug: "new-name", new_organization_name: "New collective" });
  expect(await screen.findByText("Sent back for review")).toBeVisible();
});

it("an organization request edits its address without offering a second organization name", () => {
  show("organization");
  expect(screen.getByLabelText("Organization name")).toHaveValue("Old name");
  expect(screen.getByLabelText("Suggested web address (optional)")).toHaveValue("old-name");
  expect(screen.queryByLabelText("Organization name (optional)")).toBeNull();
});

it("asks before Cancel throws away edits (screens-07 X1)", async () => {
  show("makerspace");
  fireEvent.change(screen.getByLabelText("Makerspace name"), { target: { value: "New name" } });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByRole("dialog", { name: "Leave this task?" })).toBeVisible();
});
