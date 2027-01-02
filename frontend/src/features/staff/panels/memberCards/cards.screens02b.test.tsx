import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { BulkFromFilter } from "./BulkFromFilter";
import { ReissueCardDialog } from "./CardDialogs";
import { useCardRowActions } from "./CardsRowDialogs";
import { CardsTable } from "./CardsTable";
import { PresenceCheckIn } from "./PresenceCheckIn";
import { ScanCardBox } from "./ScanCardBox";
import { SettingsTab } from "./SettingsTab";
import type { MemberCard } from "./types";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual("../../../../lib/api"), staffRequest }));

const card = (patch: Partial<MemberCard> = {}): MemberCard => ({ id: 1, card_number: 1, number_display: "TNK-1", printed_name: "Asha", membership_id: 3, is_active: true, photo_set: false,
  photo_consent_at: null, qr_active: true, print_count: 0, last_printed_at: null, issued_at: "", valid_until: "2027-01-31", photo_request_open: false, last_emailed_at: null, revoked_at: null,
  revoked_reason: "", created_at: "", updated_at: "", ...patch });
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const table = (rows: MemberCard[], status: "active" | "revoked" = "active") => wrap(<CardsTable cards={rows} status={status} loading={false} selectedIds={[]} onSelectionChange={vi.fn()}
  printingCardId={null} onPrint={vi.fn()} onReissue={vi.fn()} onRevoke={vi.fn()} />);
beforeEach(() => { staffRequest.mockReset(); });

function Rows() {
  const row = useCardRowActions(4, false);
  return <>{[card(), card({ id: 2, printed_name: "Ravi" })].map(item => <button key={item.id} type="button" onClick={() => row.onRevoke(item)}>{`Revoke ${item.printed_name}`}</button>)}{row.dialogs}</>;
}

describe("member cards (screens-02b)", () => {
  it("F10: one card's refusal is not shown on the next card", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This card is locked." }));
    wrap(<Rows />);
    fireEvent.click(screen.getByRole("button", { name: "Revoke Asha" }));
    let dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Why is it revoked/), { target: { value: "Lost it" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Revoke card" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This card is locked.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Revoke Ravi" }));
    dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Ravi");
    await waitFor(() => expect(within(dialog).queryByRole("alert")).toBeNull());
  });

  it("F20: Retry looks the same card up again", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Try later." }));
    wrap(<ScanCardBox makerspaceId={7} />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Card payload" }), { target: { value: "token-9" } });
    fireEvent.click(screen.getByRole("button", { name: "Find" }));
    fireEvent.click(await screen.findByRole("button", { name: /Try again|Retry/ }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(2));
    expect(staffRequest.mock.calls[1]).toEqual(staffRequest.mock.calls[0]);
  });

  it("F19: a failed plan list is said, not shown as Any plan only", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (path.endsWith("membership-plans")) throw new StructuredApiError(503, { detail: "Try later." }); return []; });
    wrap(<BulkFromFilter makerspaceId={4} />);
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByRole("button", { name: /Try again|Retry/ })).toBeVisible();
  });

  it("F22: shows a date, a plain revoke reason and whole words for prints and photos", () => {
    const view = table([card(), card({ id: 2, print_count: 1, last_printed_at: "2026-12-01T10:00:00Z", valid_until: "No end date" })]);
    expect(screen.queryByText("2027-01-31")).toBeNull();
    expect(screen.getByText(/2027/)).toBeVisible();
    expect(screen.getByText("No end date")).toBeVisible();
    expect(screen.getByText("Never printed")).toBeVisible();
    expect(screen.getByText(/1 print\b/)).toBeVisible();
    expect(screen.getAllByText("No photo")).toHaveLength(2);
    view.unmount();
    table([card({ is_active: false, revoked_reason: "membership_revoked" })], "revoked");
    expect(screen.getByText("Membership ended")).toBeVisible();
  });

  it("backend-B21 r4 F2: staff read why a card was revoked, in their own words", () => {
    table([card({ is_active: false, revoked_reason: "other", revoked_note: "Took tools home" })], "revoked");
    expect(screen.getByText("Other reason")).toBeVisible();
    expect(screen.getByText("Took tools home")).toBeVisible();
  });

  it("F22: the reissue dialog is one translated sentence with worded reasons", () => {
    const locale = i18n.locale;
    i18n.loadAndActivate({ locale: "de", messages: {
      [generateMessageId("Replaces card {number} for {name}. The old card stops working as soon as the new one is issued.")]: "Ersetzt Karte {number} von {name}. Die alte Karte gilt dann nicht mehr.",
      [generateMessageId("Renewed")]: "Verlängert",
    } });
    try {
      render(<ReissueCardDialog card={card()} reason="lost" pending={false} onReasonChange={vi.fn()} onClose={vi.fn()} onSubmit={vi.fn()} />);
      expect(screen.getByText("Ersetzt Karte TNK-1 von Asha. Die alte Karte gilt dann nicht mehr.")).toBeVisible();
      expect(screen.getByRole("option", { name: "Verlängert" })).toBeInTheDocument();
    } finally { i18n.activate(locale); }
  });

  it("F22: settings notes are whole sentences with a space between them", async () => {
    staffRequest.mockResolvedValue({ auto_issue: true, email_on_issue: false, public_verify: true, verify_show_plan: false, email_available: false, photo_cleanup_available: true, wallet_platforms: ["Apple"] });
    wrap(<SettingsTab makerspaceId={4} />);
    expect(await screen.findByText("Email is off for this space.")).toBeVisible();
    expect(screen.getByText("The member number and its pattern are set under Membership settings. Members can tidy their photo's background on the server. Wallet passes: Apple.")).toBeVisible();
  });

  it("F22: one hour is one hour", async () => {
    staffRequest.mockResolvedValue({ session_id: 1 });
    wrap(<PresenceCheckIn makerspaceId={4} payload="x" />);
    fireEvent.change(screen.getByLabelText("Stay"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Check in at the space" }));
    expect(await screen.findByText("Checked in for 1 hour.")).toBeVisible();
  });
});
