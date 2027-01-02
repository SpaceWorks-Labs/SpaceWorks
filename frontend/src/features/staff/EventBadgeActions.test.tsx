import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

// What the server stores (`backend/tests/answer_contracts/test_event_forms.py`).
import stored from "../../../../backend/tests/answer_contracts/fixtures/event-form-v2.json";
import type { FormSchemaV2 } from "../forms";
import { EventBadgeActions } from "./EventBadgeActions";
import type { StaffEvent } from "./eventsApi";
import type { BadgeTemplate } from "./eventsBadgeApi";

const badge: BadgeTemplate = {
  version: 2, grid_mm: 5, elements: [], fields: ["name"], paper_size: "A4", orientation: "portrait",
  page_width_mm: null, page_height_mm: null, card_width_mm: 90, card_height_mm: 55, margin_mm: 5,
  gap_mm: 2, font_size_pt: 9, name_font_size_pt: 12, text_align: "center", template: "standard", include_qr: false,
};
vi.mock("./eventsBadgeApi", () => ({
  useEventBadgeTemplate: () => ({ data: badge }),
  useSaveEventBadgeTemplate: () => ({}),
  useGenerateEventBadges: () => ({}),
}));
vi.mock("./eventBadges/DeskBadgeSwitch", () => ({ DeskBadgeSwitch: ({ canPrint }: { canPrint: boolean }) => (
  canPrint ? <button type="button">Desk badge print</button> : null
) }));
vi.mock("../../components/print-layout/PositionedLayoutEditor", () => ({ PositionedLayoutEditor: () => null }));

it("translates the built-in field label and keeps the server-authored question label", async () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Registration number")]: "Numéro d’inscription" } });
  const event = { id: 5, status: "published", title: "Showcase", badge_sensitive_fields_allowed: true,
    custom_form: [{ id: "q1", label: "Laser preference" }] } as StaffEvent;
  const view = render(<EventBadgeActions event={event} makerspaceId={7} selectedIds={[]} includeAttended={false}
    onIncludeAttended={vi.fn()} canPrint={false} />);
  try {
    screen.getByText("Badge template").closest("details")!.open = true;
    expect(await screen.findByRole("checkbox", { name: "Numéro d’inscription" })).toBeVisible();
    expect(screen.getByRole("checkbox", { name: "Laser preference" })).toBeVisible();
  } finally { view.unmount(); i18n.activate(locale); }
});

it.each(["draft", "cancelled"])("withholds desk badge printing and disables legacy preview for a %s event", status => {
  const event = { id: 5, status, title: "Showcase" } as StaffEvent;
  render(<EventBadgeActions event={event} makerspaceId={7} selectedIds={[42]} includeAttended={false} onIncludeAttended={vi.fn()} />);
  expect(screen.queryByRole("button", { name: "Desk badge print" })).toBeNull();
  expect(screen.getByRole("button", { name: "Preview" })).toBeDisabled();
});

it("offers only the marked answers of a version 2 form for printing (api-contract F3)", () => {
  const event = { id: 5, status: "published", title: "Showcase", badge_sensitive_fields_allowed: true,
    custom_form: stored.form as FormSchemaV2 } as StaffEvent;
  const view = render(<EventBadgeActions event={event} makerspaceId={7} selectedIds={[]} includeAttended={false} onIncludeAttended={vi.fn()} canPrint={false} />);
  screen.getByText("Badge template").closest("details")!.open = true;
  expect(screen.getByRole("checkbox", { name: "Team name" })).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "Track" })).toBeVisible();
  expect(screen.queryByRole("checkbox", { name: "Allergies" })).toBeNull();
  view.unmount();
  const unmarked = { ...stored.form, questions: stored.form.questions.map(({ printable: _printable, ...question }) => question) };
  render(<EventBadgeActions event={{ ...event, custom_form: unmarked as FormSchemaV2 }} makerspaceId={7} selectedIds={[]} includeAttended={false} onIncludeAttended={vi.fn()} canPrint={false} />);
  expect(screen.getByText(/mark its question/)).toBeInTheDocument();
});
