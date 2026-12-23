/** Line-web-02-r4 F6: the finance detail renders the three fields `FinancePayoutDetailView` now sends. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PayoutDetail } from "./PayoutDetail";
import { payout, scope } from "./testData";
import type { PayoutDetail as Detail } from "./types";

const { data } = vi.hoisted(() => ({ data: vi.fn() }));
vi.mock("./api", async importOriginal => ({ ...await importOriginal<typeof import("./api")>(),
  usePayout: () => ({ data: data(), isPending: false, error: null }),
  usePayoutCommand: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }),
}));
afterEach(() => vi.clearAllMocks());

/** The wire shape: integer attachment ids, the obligation's evidence and the pool version of an attached obligation. */
const detail: Detail = { ...payout, coordination_state: "attached", holds: [],
  allowed_actions: ["read", "hold", "release_hold", "acknowledge_eligibility", "cancel_unpaid"],
  attachments: [{ id: 11, generation: 1, mime: "application/pdf", bytes: 10, sha256: "a".repeat(64), state: "attached", allowed_actions: ["download"] }],
  eligibility_evidence: { attendance_revision: 2, eligible: true }, expected_pool_version: 9 };

function mount() {
  return render(<QueryClientProvider client={new QueryClient()}><PayoutDetail scope={scope} id="obligation" /></QueryClientProvider>);
}

describe("finance payout detail against the server shape", () => {
  it("offers a bound receipt", () => {
    data.mockReturnValue(detail);
    mount();
    expect(screen.getByRole("button", { name: "Open finance receipt" })).toBeEnabled();
    expect(screen.queryByText("Receipt metadata is unavailable.")).toBeNull();
  });

  it("enables the acknowledgement once the reason and confirmation are set", () => {
    data.mockReturnValue(detail);
    mount();
    expect(screen.queryByText(/Current evidence is unavailable/)).toBeNull();
    const form = screen.getByRole("form", { name: "Acknowledge eligibility correction" });
    const submit = within(form).getByRole("button", { name: "Acknowledge eligibility" });
    expect(submit).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Acknowledgement reason code"), { target: { value: "evidence_reviewed" } });
    fireEvent.click(within(form).getByRole("checkbox"));
    expect(submit).toBeEnabled();
  });

  it("lets finance cancel an attached obligation with the server's pool version", () => {
    data.mockReturnValue(detail);
    mount();
    const section = screen.getByRole("region", { name: "Cancel unpaid obligation" });
    fireEvent.change(within(section).getByLabelText("Reason code"), { target: { value: "no_liability" } });
    fireEvent.change(within(section).getByLabelText("Finance explanation"), { target: { value: "Duplicate claim." } });
    fireEvent.click(within(section).getByRole("checkbox"));
    expect(within(section).getByRole("button", { name: "Cancel unpaid obligation" })).toBeEnabled();
  });
});
