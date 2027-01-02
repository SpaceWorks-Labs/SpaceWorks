import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { EventCreatePreview } from "./EventCreatePreview";
import { EventPermissionFields, roleLabelText } from "./EventPermissionFields";
import { eventPermissionLabel } from "./eventStaffPermissions";
import { EventVenueOffersDialog } from "./EventVenueOffersDialog";
import { emptyEventForm } from "./EventFormFields";
import { renderStaffPanel } from "./staffPanelTestkit";

const locale = i18n.locale;
afterEach(() => { i18n.activate(locale); });

it("screens-01a F19: staff labels follow a language change made after the module loaded", () => {
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Speaker")]: "Intervenant", [generateMessageId("Edit details")]: "Modifier les détails",
  } });
  expect(roleLabelText("speaker")).toBe("Intervenant");
  expect(eventPermissionLabel("edit_details")).toBe("Modifier les détails");
  render(<EventPermissionFields value={[]} onChange={vi.fn()} />);
  expect(screen.getByRole("checkbox", { name: "Modifier les détails" })).toBeInTheDocument();
});

it("screens-01a F20: one place is singular", () => {
  renderStaffPanel(<EventCreatePreview values={{ ...emptyEventForm, capacity: 1 }} />);
  expect(screen.getByText(/^1 place(?!s)/)).toBeInTheDocument();
});

it("screens-01a F20: the venue fee offer never prints the raw status code", () => {
  renderStaffPanel(<EventVenueOffersDialog makerspaceId={1} eventId={2} onClose={vi.fn()} offers={[
    { action: "change_venue_fee", booking_id: null, route: "x", allowed: true, fee_status: "configured" } as never]} />);
  expect(screen.getByText("A venue fee is set for this event. Review it in Tickets & invites.")).toBeInTheDocument();
  expect(screen.queryByText(/configured/)).toBeNull();
});
