import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { ReminderMessagingPanel } from "./ReminderMessagingPanel";

const h = vi.hoisted(() => ({ save: vi.fn(), preview: vi.fn(), keys: ["lapsed"], canEdit: true }));
const kind = (key: string, label: string) => ({ key, label, event: "x", custom: null,
  defaults: { email_subject: "Default subject", email_body: "Default body", short_text: "Default short" } });
vi.mock("./reminderMessagingApi", () => ({
  useReminderSettings: () => ({ isLoading: false, error: null, refetch: vi.fn(), data: { can_edit: h.canEdit,
    routing: { fallback_order: ["whatsapp", "sms"], grace_ending_enabled: true, payment_pending_after_hours: 48, application_waiting_after_days: 3 },
    available_channels: ["whatsapp", "sms"], placeholders: ["first_name", "space_name"], whatsapp_note: "WhatsApp uses approved templates.",
    kinds: h.keys.map(key => kind(key, key === "lapsed" ? "Membership lapsed" : "Grace ending")) } }),
  useSaveReminderSettings: () => ({ mutate: h.save, isPending: false, error: null }),
  previewReminder: h.preview,
}));
beforeEach(() => { h.save.mockReset(); h.preview.mockReset(); h.keys = ["lapsed"]; h.canEdit = true; });

describe("ReminderMessagingPanel", () => {
  it("is read-only, with the reason, for staff limited to a unit (decision 2240)", () => {
    h.canEdit = false;
    render(<ReminderMessagingPanel makerspaceId={7} />);
    expect(screen.getByText("Your access is limited to part of this space, so you can read these settings but not change them.")).toBeVisible();
    for (const control of [...screen.getAllByRole("button"), ...screen.getAllByRole("textbox"), ...screen.getAllByRole("checkbox")]) expect(control).toBeDisabled();
  });

  it("says WhatsApp keeps approved templates and shows a live SMS segment count", () => {
    render(<ReminderMessagingPanel makerspaceId={7} />);
    expect(screen.getByText("WhatsApp uses approved templates.")).toBeInTheDocument();
    expect(screen.getByText(/13 characters, 1 SMS segment/)).toBeInTheDocument();
    const short = screen.getByLabelText("Short text (SMS, chat and push)");
    fireEvent.change(short, { target: { value: "x".repeat(170) } });
    expect(screen.getByText(/170 characters, 2 SMS segment/)).toBeInTheDocument();
    fireEvent.change(short, { target: { value: "café \u{1F600}" } });
    expect(screen.getByText(/Unicode encoding/)).toBeInTheDocument();
  });

  it("translates channel labels with the active locale", () => {
    const locale = i18n.locale;
    i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("WhatsApp")]: "Canal WhatsApp" } });
    const view = render(<ReminderMessagingPanel makerspaceId={7} />);
    try { expect(screen.getByRole("button", { name: "Move Canal WhatsApp down" })).toBeVisible(); }
    finally { view.unmount(); i18n.activate(locale); }
  });

  it("saves one kind's wording and reorders the fallback", () => {
    render(<ReminderMessagingPanel makerspaceId={7} />);
    fireEvent.change(screen.getByLabelText("Email subject"), { target: { value: "Hello {first_name}" } });
    fireEvent.click(screen.getByRole("button", { name: "Save wording" }));
    expect(h.save).toHaveBeenCalledWith({ wording: { lapsed: { email_subject: "Hello {first_name}", email_body: "", short_text: "" } } });
    fireEvent.click(screen.getByRole("button", { name: "Move WhatsApp down" }));
    fireEvent.click(screen.getByRole("button", { name: "Save fallback order" }));
    expect(h.save).toHaveBeenCalledWith({ routing: { fallback_order: ["sms", "whatsapp"] } }, { onSuccess: expect.any(Function) });
  });

  it("asks before own wording is replaced by the default (screens-08 S4)", () => {
    render(<ReminderMessagingPanel makerspaceId={7} />);
    fireEvent.change(screen.getByLabelText("Email subject"), { target: { value: "Our own subject" } });
    fireEvent.click(screen.getByRole("button", { name: "Use default wording" }));
    const dialog = within(screen.getByRole("dialog", { name: "Use the default wording?" }));
    expect(h.save).not.toHaveBeenCalled();
    fireEvent.click(dialog.getByRole("button", { name: "Use default wording" }));
    expect(h.save).toHaveBeenCalledWith({ wording: { lapsed: { email_subject: "", email_body: "", short_text: "" } } });
  });

  it("never switches a reminder off because its box was left empty (screens-08 F5)", () => {
    render(<ReminderMessagingPanel makerspaceId={7} />);
    const hours = screen.getByLabelText("Remind about a pending payment after (hours, 0 = never)");
    fireEvent.change(hours, { target: { value: "" } });
    expect(screen.getByRole("button", { name: "Save reminder times" })).toBeDisabled();
    fireEvent.blur(hours);
    expect(hours).toHaveValue(48);
    fireEvent.change(hours, { target: { value: "24" } });
    fireEvent.blur(hours);
    expect(h.save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save reminder times" }));
    expect(h.save).toHaveBeenCalledExactlyOnceWith({ routing: { payment_pending_after_hours: 24 } });
  });

  it("shows each kind's preview as a group, not a repeated landmark (line-web-02-r6 F4)", async () => {
    h.keys = ["lapsed", "grace_ending"];
    h.preview.mockResolvedValue({ subject: "Hi", body: "Body", short_text: "Short", sms: { segments: 1, truncated: false } });
    render(<ReminderMessagingPanel makerspaceId={7} />);
    for (const button of screen.getAllByRole("button", { name: "Preview" })) fireEvent.click(button);
    expect(await screen.findAllByRole("group", { name: "Preview" })).toHaveLength(2);
    expect(screen.queryAllByRole("region", { name: "Preview" })).toHaveLength(0);
  });
});
