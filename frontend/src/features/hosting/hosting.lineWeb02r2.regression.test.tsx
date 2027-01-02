import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { publicV1Request } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { HostingInvitePage } from "./HostingInvitePage";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));

afterEach(() => { window.history.replaceState(null, "", "/"); });

it("P8-F4 ties the organisation error to both choices and announces it", async () => {
  vi.mocked(publicV1Request).mockImplementation(async (_path, options) => {
    if (options?.method === "POST" && String(options.body).includes("organization_choice")) {
      throw new StructuredApiError(400, { organization_choice: ["Choose who owns the space."] });
    }
    return { expires_at: "2027-01-15T12:00:00Z", inviter_name: "Harbour Works", join_organization_name: "Harbour Group",
      space_name: "Lab", applicant_email: "mira@example.test", invite_note: "" };
  });
  window.history.replaceState(null, "", "/hosting/invite#token=test-invitation");
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><HostingInvitePage /></MemoryRouter></QueryClientProvider>);
  await screen.findByText(/Who owns the space/);
  fireEvent.submit(document.getElementById("hosting-invite-form")!);
  const message = await screen.findByText("Choose who owns the space.");
  await waitFor(() => expect(message).toHaveAttribute("role", "alert"));
  expect(message.id).not.toBe("");
  for (const name of [/Join Harbour Group/, "Create my own organization"]) {
    expect(screen.getByRole("radio", { name })).toHaveAccessibleDescription(expect.stringContaining("Choose who owns the space."));
  }
});
