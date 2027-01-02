/** Line-web-02-r3 F13: every payout screen renders against the server's published action names. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import serverActions from "./payoutActions.json";
import { CancelObligation } from "./CancelObligation";
import { MemberPayoutDetail } from "./MemberPayoutDetail";
import { MemberPayoutHistory } from "./MemberPayoutHistory";
import { PayeeReview } from "./PayeeReview";
import { PayoutDetail } from "./PayoutDetail";
import { PayoutHolds } from "./PayoutHolds";
import { PayoutQueue } from "./PayoutQueue";
import { entry, payout, payeeContext, scope } from "./testData";
import { PAYOUT_ACTIONS } from "./types";
import type { PayoutAction, PayoutDetail as Detail } from "./types";

const { data, context } = vi.hoisted(() => ({ data: vi.fn(), context: vi.fn() }));
vi.mock("./api", async importOriginal => ({ ...await importOriginal<typeof import("./api")>(),
  usePayout: () => ({ data: data() }), useMemberPayout: () => ({ data: data() }),
  usePayouts: () => ({ data: { count: 1, next: null, previous: null, results: [data()] } }),
  useMemberPayoutHistory: () => ({ data: { count: 1, next: null, previous: null, results: [data()] } }),
  usePayoutCommand: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }),
  usePayeeContext: () => ({ data: context(), isPending: false, error: null }),
}));
afterEach(() => vi.clearAllMocks());

/** The finance detail as `FinancePayoutDetailView` sends it: no per-row `allowed_actions`, holds with their action. */
function server(actions: PayoutAction[], extra: Partial<Detail> = {}): Detail {
  return { ...payout, attachments: undefined, allowed_actions: actions, ...extra };
}
function mount(ui: ReactElement) {
  return render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
}

describe("payout action vocabulary", () => {
  it("uses exactly the server's names (shared fixture with the backend test)", () => {
    expect([...PAYOUT_ACTIONS]).toEqual(serverActions);
  });
  it("finance detail offers reveal for payee_reveal", () => {
    data.mockReturnValue(server(["read", "payee_reveal"]));
    mount(<PayoutDetail scope={scope} id="obligation" />);
    expect(screen.getByRole("button", { name: "Reveal for inspection" })).toBeVisible();
  });
  it("queue and owner history open rows for read, and select export rows for masked_export", () => {
    data.mockReturnValue(server(["read", "masked_export"]));
    const view = mount(<PayoutQueue scope={scope} onOpen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Review obligation" })).toBeVisible();
    expect(screen.getByRole("checkbox")).toBeVisible();
    view.unmount();
    mount(<MemberPayoutHistory actorId={73} onOpen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "View reimbursement" })).toBeVisible();
  });
  it("cancel_unpaid, payee_verify and payee_request_correction show their controls", () => {
    mount(<><CancelObligation scope={scope} payout={server(["cancel_unpaid"])} />
      <PayeeReview scope={scope} payout={server(["payee_verify", "payee_request_correction"])} /></>);
    expect(screen.getByRole("button", { name: "Cancel unpaid obligation" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Verify inspected routing" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Request owner correction" })).toBeVisible();
  });
  it("release_hold opens a form only for a hold that is still active", () => {
    mount(<PayoutHolds scope={scope} payout={server(["release_hold"], { holds: [
      { id: "active", kind: "eligibility", action: "hold", releases_id: null, reason_code: "dispute_open", note: "", hold_until: null },
      { id: "old", kind: "eligibility", action: "hold", releases_id: null, reason_code: "dispute_open", note: "", hold_until: null },
      { id: "release", kind: "eligibility", action: "release", releases_id: "old", reason_code: "dispute_resolved", note: "", hold_until: null },
    ] })} />);
    expect(screen.getByRole("form", { name: "Release hold active" })).toBeVisible();
    expect(screen.queryByRole("form", { name: "Release hold old" })).toBeNull();
    expect(screen.queryByRole("form", { name: "Release hold release" })).toBeNull();
  });
  it("amend offers a correction on each chain tip only", () => {
    data.mockReturnValue(server(["read", "amend"], { entries: [entry, { ...entry, id: "fix", amends_id: entry.id }] }));
    mount(<PayoutDetail scope={scope} id="obligation" />);
    expect(screen.getAllByRole("button", { name: "Correct recording error" })).toHaveLength(1);
  });
  it("owner detail collects routing for payee_submit and offers deletion for payee_delete", () => {
    const actions: PayoutAction[] = ["read", "payee_submit", "payee_reveal", "payee_delete"];
    data.mockReturnValue({ ...server(actions), payee: { state: "payee_not_requested" } });
    context.mockReturnValue({ ...payeeContext, allowed_actions: actions });
    mount(<MemberPayoutDetail actorId={73} id="obligation" />);
    const routing = within(screen.getByRole("region", { name: "Your payment routing" }));
    expect(routing.getByLabelText("Country and payment method")).toBeVisible();
    expect(routing.getByRole("button", { name: "Delete retained routing details" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Reveal for inspection" })).toBeVisible();
  });
});
