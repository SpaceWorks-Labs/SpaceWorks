import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { RoleApplication } from "../../events/contributions/types";
import { IssueRoleCertificate } from "./IssueRoleCertificate";

vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn(async (path: string) => path.endsWith("/eligibility/") ? { event_version: 3 }
    : path.endsWith("/bulk/") ? { id: 5, state: "queued", total: 1, completed: 0, failed: 0, failures: [] }
    : { id: 5, state: "completed", total: 1, completed: 0, failed: 1, failures: [{ id: 1, reason: "Their details do not fit." }] }) }));

it("says why a single role certificate was not made", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><IssueRoleCertificate eventId={7}
    role={{ id: 4, role: "volunteer", state: "completed" } as RoleApplication} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Issue thank-you certificate" }));
  const confirm = await screen.findByRole("button", { name: "Confirm issue" });
  await vi.waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  expect(await screen.findByRole("alert")).toHaveTextContent("Their details do not fit.");
});
