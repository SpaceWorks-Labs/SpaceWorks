import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ChannelPreferences } from "./ChannelPreferences";
import { PlatformNoticeChoices } from "./PlatformNoticeChoices";

const h = vi.hoisted(() => ({ mutate: vi.fn(), platform: vi.fn(), pending: false, error: null as Error | null }));
vi.mock("./channelsApi", () => ({
  useSavePreferences: () => ({ mutate: h.mutate, isPending: h.pending, error: h.error }),
  useSavePlatformPreferences: () => ({ mutate: h.platform, isPending: h.pending, error: h.error }),
}));
beforeEach(() => { h.mutate.mockReset(); h.platform.mockReset(); h.pending = false; h.error = null; });

describe("security and optional notice choices", () => {
  it("locks required security notices on with the reason while optional grants can be switched off", () => {
    render(<PlatformNoticeChoices makerspaceId={7} member events={[
      { key: "account.access_restored", enabled: true, mandatory: true, reason: "Required for account security." },
      { key: "organization.authority_granted", enabled: true, mandatory: false, reason: "" },
    ]} />);
    const security = screen.getByRole("checkbox", { name: "Account access restored" });
    expect(security).toBeChecked(); expect(security).toBeDisabled();
    expect(screen.getByText("Required for account security.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Organization authority granted or restored" }));
    fireEvent.click(screen.getByRole("button", { name: "Save account notice choices" }));
    expect(h.platform).toHaveBeenCalledWith({ "organization.authority_granted": false }, expect.any(Object));
  });

  it("edits an optional event without enabling any extra category channel", () => {
    render(<ChannelPreferences makerspaceId={7} member connected={new Set()} preferences={[{
      category: "payments", channels: ["email"], email_fallback: false, available_channels: ["email", "in_app"],
      events: [{ key: "event_payout.approved", enabled: true, mandatory: false, reason: "" }],
    }]} />);
    fireEvent.click(screen.getByText("Choose events in this category"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Payments: Payout approved" }));
    fireEvent.click(screen.getByRole("button", { name: "Save choices" }));
    expect(h.mutate).toHaveBeenCalledWith([expect.objectContaining({ category: "payments", channels: ["email"],
      email_fallback: false, event_overrides: { "event_payout.approved": false } })], expect.any(Object));
    expect(screen.getByRole("checkbox", { name: "Payments: Inbox" })).not.toBeChecked();
  });

  it("shows a save refusal and disables optional edits while saving", () => {
    h.pending = true; h.error = new Error("Access changed");
    render(<PlatformNoticeChoices makerspaceId={7} member events={[
      { key: "organization.authority_summary", enabled: true, mandatory: false, reason: "" },
    ]} />);
    expect(screen.getByRole("checkbox", { name: "Organization governor summaries" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("Access changed");
    expect(screen.getByRole("button", { name: "Save account notice choices" })).toBeDisabled();
  });

  it("shows the reviewed private media without promising endpoint or source eligibility", () => {
    render(<ChannelPreferences makerspaceId={7} connected={new Set()} preferences={[{
      category: "api_access", channels: ["in_app"], email_fallback: false, available_channels: ["in_app"],
      events: [{ key: "platform_limit.warning", enabled: true, mandatory: false, reason: "",
        sources: [{ source_kind: "platform.limit", event: "platform_limit.warning", audience: "space_manager",
          media: ["in_app"], rooms: false, unsupported_reason: "private_summary" }],
        support: { version: 1, reviewed: true, reason: "", channels: [{ channel: "in_app", available: true,
          reason: "source_and_recipient_proof_required" }] } }],
    }]} />);
    fireEvent.click(screen.getByText("Choose events in this category"));
    expect(screen.getByText(/^Supported channels:/)).toBeInTheDocument();
    expect(screen.getByText("Private notice. No room broadcast.")).toBeInTheDocument();
    expect(screen.getByText("Delivery also requires current access, enabled channels and a verified connection.")).toBeInTheDocument();
    expect(h.mutate).not.toHaveBeenCalled();
  });
});
