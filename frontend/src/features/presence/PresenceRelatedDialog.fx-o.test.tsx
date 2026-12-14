import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { PresenceRelatedDialog } from "./PresenceRelatedDialog";

vi.mock("./api", async original => ({ ...await original<typeof import("./api")>(), presenceApi: {
  related: vi.fn().mockResolvedValue({ event: { title: "Open day", registration_status: "checked_in",
    starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z" }, booking: null, machine_sessions: [] }),
} }));

it("uses the translated registration label on related presence activity", async () => {
  const previous = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Checked in")]: "Arrivée confirmée" } });
  try {
    render(<QueryClientProvider client={new QueryClient()}>
      <PresenceRelatedDialog makerspaceId={7} accountId={4} name="Alex" onClose={vi.fn()} />
    </QueryClientProvider>);
    expect(await screen.findByText(/Arrivée confirmée/)).toBeVisible();
  } finally { i18n.activate(previous); }
});
