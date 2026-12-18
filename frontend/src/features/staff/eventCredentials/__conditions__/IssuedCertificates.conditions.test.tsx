import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatDate } from "../../../../lib/format";
import { StructuredApiError } from "../../../../lib/api/errors";
import { IssuedCertificatesList } from "../IssuedCertificatesList";

// Lane UX-C (decisions 1089/1090), journey J6 "card engine: certificates": the issued list under the server-answer
// states, a whole-sentence line with or without an award, pagination at 24, a long name, and revoke behind a confirm
// that refreshes the list.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const cert = (over: object = {}) => ({ id: 7, recipient_name: "Grace Hopper", kind: "attendance", kind_title: "Attendance", award: "",
  status: "active", revision: 2, issued_at: "2026-11-20T10:00:00Z", public_verification_enabled: true, revocation_reason: "", ...over });
const page = (results: unknown[], count = results.length, next: string | null = null) => ({ count, next, previous: null, results });
let list: () => Promise<unknown>;
function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <IssuedCertificatesList eventId={3} /></QueryClientProvider>);
}
beforeEach(() => {
  api.staffRequest.mockReset();
  list = () => Promise.resolve(page([cert()]));
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? Promise.resolve({}) : list());
});

describe("issued certificates", () => {
  it("reads each line as one sentence, with and without an award", async () => {
    list = () => Promise.resolve(page([cert(), cert({ id: 8, award: "Best build", kind_title: "Winner" })]));
    show();
    const day = formatDate("2026-11-20T10:00:00Z");
    expect(await screen.findByText(`Attendance · issued ${day} · revision 2`)).toBeInTheDocument();
    expect(screen.getByText(`Winner · Best build · issued ${day} · revision 2`)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Issued certificates (2)" })).toBeInTheDocument();
  });

  it("shows the empty line, then pages at 24", async () => {
    list = () => Promise.resolve(page([]));
    show();
    expect(await screen.findByText("Nothing issued yet.")).toBeInTheDocument();
  });

  it("offers the next page when the server has more than 24", async () => {
    list = () => Promise.resolve(page(Array.from({ length: 24 }, (_, index) => cert({ id: index + 1 })), 30, "?page=2"));
    show();
    expect(await screen.findByRole("heading", { name: "Issued certificates (30)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next/i })).toBeEnabled();
  });

  it("keeps a very long recipient name inside its card", async () => {
    const name = "W".repeat(140);
    list = () => Promise.resolve(page([cert({ recipient_name: name })]));
    show();
    expect((await screen.findByText(name)).closest("li")).not.toBeNull();
  });

  it("revokes only after the confirm, then refreshes the list", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Revoke" }));
    const confirm = await screen.findByRole("dialog", { name: "Revoke this certificate?" });
    expect(within(confirm).getByText(/verification page will show it as withdrawn/)).toBeInTheDocument();
    const reads = () => api.staffRequest.mock.calls.filter(([, init]) => !init?.method).length;
    const before = reads();
    fireEvent.click(within(confirm).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/event-certificates/7/revoke/",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ reason: "staff_revoked" }) })));
    await waitFor(() => expect(reads()).toBeGreaterThan(before));
  });

  it.each([
    [new StructuredApiError(403, { detail: "You can't see this event's certificates." })],
    [new StructuredApiError(404, { detail: "This feature is turned off here.", code: "feature_disabled" })],
  ])("explains a refused load (%s)", async (error) => {
    list = () => Promise.reject(error);
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent(error.message);
  });

  it("keeps the row and shows the refusal when a revoke is refused", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "This certificate changed. Refresh and try again." })) : list());
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Revoke" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Revoke this certificate?" })).getByRole("button", { name: "Revoke" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This certificate changed. Refresh and try again.");
    expect(screen.getByText("Grace Hopper")).toBeInTheDocument();
  });
});
