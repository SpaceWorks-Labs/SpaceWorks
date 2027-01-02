import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { emptyVenue, type EventWebsite } from "../events/websiteTypes";
import { EventWebsiteLayout } from "./EventWebsiteLayout";

it("localizes the group and venue labels", () => {
  const previous = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Welcome")]: "Accueil",
    [generateMessageId("Venue name")]: "Nom du lieu",
  } });
  try {
    render(<EventWebsiteLayout page={{ venue: emptyVenue() } as EventWebsite} onChange={vi.fn()} disabled={false} />);
    expect(screen.getByRole("checkbox", { name: "Accueil" })).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Nom du lieu" })).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: "HERO" })).toBeNull();
  } finally { i18n.activate(previous); }
});
