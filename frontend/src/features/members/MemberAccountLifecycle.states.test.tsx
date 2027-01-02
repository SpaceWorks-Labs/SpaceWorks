import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): the privacy section said "This space asks for no optional consents."
// while loading and on a failed read, and offered a new erasure request before it knew one was open.
const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), memberRequest }));

import { StructuredApiError } from "../../lib/api";
import { MemberPrivacy } from "./MemberAccountLifecycle";

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemberPrivacy makerspaceId={4} consentOn erasureOn /></QueryClientProvider>);

describe("MemberPrivacy server states", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows loading, not 'no consents', while the ledger loads", () => {
    memberRequest.mockReturnValue(new Promise(() => undefined));
    show();
    expect(screen.getByText("Loading your consents…")).toBeInTheDocument();
    expect(screen.queryByText("This space asks for no optional consents.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Ask to erase my data" })).toBeNull();
  });

  it("explains a failed read with Retry, and recovers", async () => {
    let fail = true;
    memberRequest.mockImplementation((path: string) => {
      if (fail) return Promise.reject(new StructuredApiError(503, { detail: "Temporarily unavailable." }));
      return Promise.resolve(path.endsWith("/consents")
        ? { purposes: [{ key: "photos", label: "Photos", description: "" }], notice_version: "1", consents: [] }
        : []);
    });
    show();
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Retry" })).toHaveLength(2));
    const retries = screen.getAllByRole("button", { name: "Retry" });
    expect(screen.queryByText("This space asks for no optional consents.")).toBeNull();
    fail = false;
    retries.forEach((button) => fireEvent.click(button));
    expect(await screen.findByRole("checkbox", { name: "Photos" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Ask to erase my data" })).toBeVisible();
  });

  it("gives a refusal its message without Retry", async () => {
    memberRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Only members of this space can see this." }));
    show();
    expect((await screen.findAllByText("Only members of this space can see this.")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});
