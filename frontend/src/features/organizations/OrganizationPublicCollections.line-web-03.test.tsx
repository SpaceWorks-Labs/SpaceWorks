import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { i18n } from "../../lib/i18n";
import { OrganizationPublicEventPeriod } from "./OrganizationPublicCollections";

vi.mock("./publicOrganizationsApi", () => ({ usePublicOrganizationEvents: () => ({ isLoading: true }) }));

it("translates the entire past-event loading message", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Loading past events…")]: "Chargement des événements passés…",
  } });
  const view = render(<OrganizationPublicEventPeriod slug="guild" period="past" />);
  try {
    expect(screen.getByText("Chargement des événements passés…")).toBeVisible();
    expect(screen.queryByText("Loading past events…")).toBeNull();
  } finally { view.unmount(); i18n.activate(locale); }
});
