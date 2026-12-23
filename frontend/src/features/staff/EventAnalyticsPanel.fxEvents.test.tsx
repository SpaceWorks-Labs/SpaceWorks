import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { EventAnalyticsPanel } from "./EventAnalyticsPanel";

vi.mock("./eventProgramme/EventProgrammeAnalytics", () => ({ EventProgrammeAnalytics: () => null }));
vi.mock("./eventCommunicationsApi", () => ({
  useEventAnalytics: () => ({ query: { data: { typed_rows: [{ registrations: 7, attended: 3 }] }, isLoading: false, error: null },
    filters: new URLSearchParams() }),
}));

// persona-fx-events (Lingui, decided class): the stat labels were bare English module constants.
it("translates the analytics stat labels in the active locale", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "de", messages: {
    [generateMessageId("Registrations")]: "Anmeldungen", [generateMessageId("Attended")]: "Teilgenommen",
  } });
  const view = render(<EventAnalyticsPanel makerspaceId={1} eventId={2} endsAt="2099-01-01" features={[]} />);
  try {
    expect(screen.getByText("Anmeldungen")).toBeInTheDocument();
    expect(screen.getByText("Teilgenommen")).toBeInTheDocument();
    expect(screen.queryByText("Registrations")).toBeNull();
  } finally { view.unmount(); i18n.activate(locale); }
});
