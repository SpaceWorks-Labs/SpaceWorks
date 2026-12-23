import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { OfflineClaim } from "./donationsApi";
import { GuestClaimNotice } from "./GuestClaimNotice";
import { GuestPaidClaim } from "./GuestPaidClaim";

// line-web-02-r7 F1 (WCAG 2.2 SC 4.1.3): both result messages used to mount together with their role="status" node
// (`if (x) { return <p role="status">`), so assistive technology never heard them. The node now exists first.
const { claim } = vi.hoisted(() => ({ claim: vi.fn() }));
vi.mock("./donationsApi", async () => ({
  ...await vi.importActual<typeof import("./donationsApi")>("./donationsApi"),
  donationsApi: { claim },
}));
afterEach(() => { cleanup(); claim.mockReset(); });

describe("guest payment claim live regions", () => {
  it("announces the thanks in the status node that existed before Tell the space", async () => {
    claim.mockResolvedValue({ id: 1, status: "submitted" });
    const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><GuestPaidClaim token="tok" /></QueryClientProvider>);
    const status = screen.getByRole("status");
    expect(status).toBeEmptyDOMElement();
    fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR99" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    await waitFor(() => expect(status).toHaveTextContent("Thanks. The space will confirm your payment and send your receipt."));
    expect(screen.getAllByRole("status")).toEqual([status]);
    expect(status).not.toHaveClass("sr-only");
    expect(screen.queryByRole("form", { name: "Tell the space you paid" })).toBeNull();
  });

  it("changes the claim notice in place when an open claim is rejected", () => {
    const row = { id: 3, method: "upi", reference: "UTR777", paid_on: "2026-11-02", decision_note: "No transfer with that UTR.",
      created_at: "2026-11-02T10:00:00Z" };
    const view = render(<GuestClaimNotice claim={{ ...row, status: "submitted" } as OfflineClaim} />);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(/You told the space you paid on .* \(reference UTR777\)/);
    view.rerender(<GuestClaimNotice claim={{ ...row, status: "rejected" } as OfflineClaim} />);
    expect(screen.getByRole("status")).toBe(status);
    expect(status).toHaveTextContent(/couldn't match the payment you reported on .* \(reference UTR777\)/);
    expect(status).toHaveTextContent("No transfer with that UTR.");
    view.rerender(<GuestClaimNotice claim={{ ...row, status: "confirmed" } as OfflineClaim} />);
    expect(screen.getByRole("status")).toBe(status);
    expect(status).toBeEmptyDOMElement();
    expect(status).toHaveClass("sr-only");
  });
});
