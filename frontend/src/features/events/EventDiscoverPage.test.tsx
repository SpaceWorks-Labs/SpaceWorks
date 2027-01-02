import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { publicV1Request } from "../../lib/api";
import { EventDiscoverPage } from "./EventDiscoverPage";
import { wokuOff, wokuOn, wokus } from "../../test/woku";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), publicV1Request: vi.fn(),
}));

it("translates availability and uses the singular and plural registration messages", async () => {
  const event = { description: "", image_url: null, date: "2026-11-01T10:00:00Z", location: "Lab", makerspace_name: "Forge" };
  vi.mocked(publicV1Request).mockImplementation(async path => path.includes("/organizers/")
    ? { next: null, results: [] }
    : { count: 2, next: null, results: [
      { ...event, url: "/one", title: "Laser intro", availability: "Full", registration_count: 1 },
      { ...event, url: "/two", title: "Laser practice", availability: "Available", registration_count: 2 },
    ] });
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Full")]: "Complet",
    [generateMessageId("Available")]: "Disponible",
    [generateMessageId("{registrationCount, plural, one {# registered} other {# registered}}")]:
      "{registrationCount, plural, one {# personne inscrite} other {# personnes inscrites}}",
  } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(<QueryClientProvider client={client}><MemoryRouter><EventDiscoverPage /></MemoryRouter></QueryClientProvider>);
  try {
    expect(await screen.findByText("Complet")).toBeVisible();
    expect(screen.getByText("Disponible")).toBeVisible();
    expect(screen.getByText("1 personne inscrite")).toBeVisible();
    expect(screen.getByText("2 personnes inscrites")).toBeVisible();
  } finally { view.unmount(); client.clear(); i18n.activate(locale); }
});

// screens-01a-r4 F2: the chip and the line beside it name the same day, the event's own.
it.each([["Pacific/Kiritimati", "January 16, 2027"], ["Pacific/Pago_Pago", "January 15, 2027"]])(
  "shows the event's own day in %s", async (timezone_name, day) => {
    vi.mocked(publicV1Request).mockImplementation(async path => path.includes("/organizers/")
      ? { next: null, results: [] }
      : { count: 1, next: null, results: [{ url: "/one", title: "Night market", description: "", image_url: null, location: "Lab", makerspace_name: "Forge",
        availability: "Available", registration_count: null, date: "2027-01-15T11:00:00Z", starts_at: "2027-01-15T11:00:00Z", timezone_name }] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><EventDiscoverPage /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByLabelText(day)).toBeVisible();
  });

it.each([["/discover", "nothing-here"], ["/discover?q=zzz", "lost-page"]])("an empty result at %s shows Woku %s", async (entry, pose) => {
  vi.mocked(publicV1Request).mockImplementation(async () => ({ count: 0, next: null, results: [] }));
  wokuOn();
  try {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}><EventDiscoverPage /></MemoryRouter></QueryClientProvider>);
    await screen.findByText(/No events match/);
    expect(wokus()).toEqual([pose]);
  } finally { wokuOff(); }
});
