import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { announcerRegion } from "../../test/announcer";
import { HostingInvitePage } from "./HostingInvitePage";

const submit = vi.hoisted(() => ({ isSuccess: false }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));
vi.mock("./hostingApi", async importOriginal => ({ ...await importOriginal<typeof import("./hostingApi")>(),
  useSubmitHostingInvitation: () => ({ isSuccess: submit.isSuccess, isPending: false, error: null, mutate: vi.fn() }) }));

afterEach(() => { window.history.replaceState(null, "", "/"); submit.isSuccess = false; });

// Decision 2178: "Check your email" mounted with its own status region, so screen readers never read it.
it("reads the sent request through the region mounted before it", async () => {
  vi.mocked(publicV1Request).mockResolvedValue({ expires_at: "2027-01-15T12:00:00Z", inviter_name: "Harbour Works",
    join_organization_name: null, space_name: "", applicant_email: "mira@example.test", invite_note: "" });
  window.history.replaceState(null, "", "/hosting/invite#token=test-invitation");
  const client = new QueryClient();
  const page = () => <QueryClientProvider client={client}><MemoryRouter><HostingInvitePage /></MemoryRouter></QueryClientProvider>;
  const view = render(page());
  await screen.findByRole("button", { name: "Send request" });
  const region = announcerRegion();
  expect(region).toBeEmptyDOMElement();
  submit.isSuccess = true;
  view.rerender(page());
  await waitFor(() => expect(region).toHaveTextContent("Check your email to confirm your request."));
  expect(region.isConnected).toBe(true);
});
