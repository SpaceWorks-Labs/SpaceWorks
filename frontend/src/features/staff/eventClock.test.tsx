// The organiser's browser is in Berlin, whatever machine runs this.
process.env.TZ = "Europe/Berlin";
import { useState } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventTimeInput, EventTimeZone } from "../events/EventTimeInput";
import type { EventWebsite } from "../events/websiteTypes";
import { EventFields, emptyEventForm, payloadFor, valuesFor, type EventFormValues } from "./EventFormFields";
import { EventInvitesPanel } from "./EventInvitesPanel";
import { EventPromosPanel } from "./EventPromosPanel";
import { EventSeriesFields, emptySeriesForm, seriesPayload, type SeriesFormValues } from "./EventSeriesForm";
import { EventTicketsPanel } from "./EventTicketsPanel";
import { EventWebsiteSchedule } from "./EventWebsiteSchedule";
import { timeZoneChoices } from "./eventSeriesRecurrence";
import type { StaffEvent } from "./eventsApi";

// screens-01a-r2 F1: every event form types and shows times on the event's own clock. Each case uses two zones, so at
// least one differs from the machine that runs the test, whatever zone that is.
const create = vi.hoisted(() => vi.fn());
vi.mock("./pricing/PricingNote", () => ({ EventPriceNote: () => null }));
vi.mock("./EventBulkInvites", () => ({ EventBulkInvites: () => null }));
vi.mock("./EventWebsiteDelays", () => ({ EventWebsiteDelays: () => null }));
vi.mock("./eventTicketingApi", async original => ({ ...(await original<typeof import("./eventTicketingApi")>()),
  useEventTicketing: () => ({ rows: { data: { count: 0, results: [] } }, create: { mutate: create }, revoke: {} }) }));

beforeEach(() => create.mockReset());
const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

let latest: EventFormValues;
function Form({ zone, initial = {}, ...rest }: { zone: string; initial?: Partial<EventFormValues>; canEditSchedule?: boolean }) {
  const [values, setValues] = useState<EventFormValues>({ ...emptyEventForm, timezone_name: zone, ...initial });
  latest = values;
  return <EventFields values={values} setValues={setValues} {...rest} />;
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const pickZone = (zone: string) => fireEvent.change(screen.getByLabelText("Event time zone"), { target: { value: zone } });

describe("the event's own times", () => {
  it("an organiser in Berlin types and rereads an event in Kolkata on Kolkata's clock", () => {
    expect(new Date(2027, 0, 15, 18).toISOString()).toBe("2027-01-15T17:00:00.000Z"); // the browser's clock is Berlin's
    wrap(<Form zone="Asia/Kolkata" />);
    type("Starts", "2027-01-15T18:00");
    expect(payloadFor(latest).starts_at).toBe("2027-01-15T12:30:00.000Z"); // 13:30 in Berlin
    expect(valuesFor({ timezone_name: "Asia/Kolkata", starts_at: "2027-01-15T12:30:00Z", ends_at: "2027-01-15T13:30:00Z" } as StaffEvent).starts_at).toBe("2027-01-15T18:00");
  });

  it.each([["Asia/Kolkata", "2027-01-15T12:30:00.000Z"], ["America/New_York", "2027-01-15T23:00:00.000Z"], ["Europe/Berlin", "2027-01-15T17:00:00.000Z"]])(
    "18:00 typed for an event in %s is 18:00 there", (zone, instant) => {
      wrap(<Form zone={zone} />);
      type("Starts", "2027-01-15T18:00");
      expect(payloadFor(latest).starts_at).toBe(instant);
      expect(screen.getAllByText(`Event time (${zone}).`)).toHaveLength(2);
    });

  it.each([["Asia/Kolkata", "2027-01-15T18:00"], ["America/New_York", "2027-01-15T07:30"]])("shows a saved event on its clock (%s) and saves it unchanged", (zone, wall) => {
    const event = { title: "Night", description: "", location: "", tags: [], timezone_name: zone, starts_at: "2027-01-15T12:30:00Z", ends_at: "2027-01-15T13:30:00Z",
      registration_cutoff_at: "2027-01-15T12:30:00Z" } as unknown as StaffEvent;
    const values = valuesFor(event);
    expect(values.starts_at).toBe(wall);
    expect(values.registration_cutoff_at).toBe(wall);
    expect(payloadFor(values)).toMatchObject({ starts_at: "2027-01-15T12:30:00.000Z", registration_cutoff_at: "2027-01-15T12:30:00.000Z" });
  });

  it("keeps 18:00 at 18:00 across the clock change in Berlin", () => {
    wrap(<Form zone="Europe/Berlin" />);
    type("Starts", "2027-03-27T18:00"); type("Ends", "2027-03-28T18:00");
    expect(payloadFor(latest)).toMatchObject({ starts_at: "2027-03-27T17:00:00.000Z", ends_at: "2027-03-28T16:00:00.000Z" });
  });

  it("says so when the typed hour is skipped by the clock change", () => {
    wrap(<Form zone="Europe/Berlin" />);
    type("Starts", "2027-03-28T02:30");
    expect(screen.getByText(/this time does not exist. It is saved as 03:30/)).toBeVisible();
    expect(payloadFor(latest).starts_at).toBe("2027-03-28T01:30:00.000Z");
    type("Starts", "2027-03-28T04:30");
    expect(screen.queryByText(/does not exist/)).toBeNull();
  });

  it("says that the first one is saved when the typed hour comes twice (screens-01a-r3 F3)", () => {
    wrap(<Form zone="Europe/Berlin" />);
    type("Starts", "2027-10-31T02:30");
    expect(screen.getByText("Event time (Europe/Berlin). This time comes twice that night; the first one is saved.")).toBeVisible();
    expect(payloadFor(latest).starts_at).toBe("2027-10-31T00:30:00.000Z");
    type("Starts", "2027-10-31T03:30");
    expect(screen.queryByText(/comes twice/)).toBeNull();
  });

  it("a stored second hour stays the second until it is typed over", () => {
    const stored = valuesFor({ title: "Night", description: "", location: "", tags: [], timezone_name: "Europe/Berlin",
      starts_at: "2027-10-31T01:30:00Z", ends_at: "2027-10-31T05:00:00Z", registration_cutoff_at: null } as unknown as StaffEvent);
    expect(payloadFor(stored)).toMatchObject({ starts_at: "2027-10-31T01:30:00.000Z", ends_at: "2027-10-31T05:00:00.000Z" });
    wrap(<Form zone="Europe/Berlin" initial={stored} />);
    expect(screen.getByLabelText("Starts")).toHaveValue("2027-10-31T02:30");
    expect(screen.getByText(/comes twice that night; the second one is saved/)).toBeVisible();
    type("Starts", "2027-10-31T02:45");
    expect(payloadFor(latest).starts_at).toBe("2027-10-31T00:45:00.000Z");
  });
});

describe("changing the zone", () => {
  it("asks before typed times change meaning, and Cancel changes nothing", () => {
    wrap(<Form zone="Europe/Berlin" initial={{ starts_at: "2027-01-15T18:00", ends_at: "2027-01-15T20:00" }} />);
    pickZone("Asia/Kolkata");
    const dialog = screen.getByRole("dialog", { name: "Change the event's time zone?" });
    expect(latest.timezone_name).toBe("Europe/Berlin");
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep Europe/Berlin" }));
    expect(latest).toMatchObject({ timezone_name: "Europe/Berlin", starts_at: "2027-01-15T18:00" });
  });

  it("keeps the typed hours, or the moment, as chosen", () => {
    const { unmount } = wrap(<Form zone="Europe/Berlin" initial={{ starts_at: "2027-01-15T18:00", ends_at: "2027-01-15T20:00" }} />);
    pickZone("Asia/Kolkata");
    fireEvent.click(screen.getByRole("button", { name: "Keep the hours" }));
    expect(payloadFor(latest)).toMatchObject({ timezone_name: "Asia/Kolkata", starts_at: "2027-01-15T12:30:00.000Z" });
    unmount();
    wrap(<Form zone="Europe/Berlin" initial={{ starts_at: "2027-01-15T18:00", ends_at: "2027-01-15T20:00", registration_cutoff_at: "2027-01-15T10:00" }} />);
    pickZone("Asia/Kolkata");
    fireEvent.click(screen.getByRole("button", { name: "Keep the moment" }));
    expect(latest).toMatchObject({ timezone_name: "Asia/Kolkata", starts_at: "2027-01-15T22:30", ends_at: "2027-01-16T00:30", registration_cutoff_at: "2027-01-15T14:30" });
    expect(payloadFor(latest).starts_at).toBe("2027-01-15T17:00:00.000Z");
  });

  it.each([["2027-10-31T05:30", "2027-10-31T00:00:00.000Z"], ["2027-10-31T06:00", "2027-10-31T00:30:00.000Z"], ["2027-10-31T07:00", "2027-10-31T01:30:00.000Z"]])(
    "keeps the moment of %s in Kolkata when Berlin's hour comes twice (screens-01a-r3 F3)", (starts_at, instant) => {
      wrap(<Form zone="Asia/Kolkata" canEditSchedule={false} initial={{ starts_at, ends_at: "2027-10-31T12:00" }} />);
      expect(payloadFor(latest).starts_at).toBe(instant);
      pickZone("Europe/Berlin");
      fireEvent.click(screen.getByRole("button", { name: "Keep the moment" }));
      expect(payloadFor(latest)).toMatchObject({ timezone_name: "Europe/Berlin", starts_at: instant, ends_at: "2027-10-31T06:30:00.000Z" });
      pickZone("Asia/Kolkata");
      fireEvent.click(screen.getByRole("button", { name: "Keep the moment" }));
      expect(latest.starts_at).toBe(starts_at);
    });

  it("keeping the hours of a stored second hour keeps the hours", () => {
    wrap(<Form zone="Europe/Berlin" initial={{ starts_at: "2027-10-31T01:30:00.000Z", ends_at: "2027-10-31T07:00" }} />);
    pickZone("Asia/Kolkata");
    fireEvent.click(screen.getByRole("button", { name: "Keep the hours" }));
    expect(latest.starts_at).toBe("2027-10-31T02:30");
  });

  it("does not ask before a time is typed", () => {
    wrap(<Form zone="Europe/Berlin" />);
    pickZone("Asia/Kolkata");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(latest.timezone_name).toBe("Asia/Kolkata");
  });

  it("offers staff without the schedule permission only the choice that moves nothing", () => {
    wrap(<Form zone="Europe/Berlin" canEditSchedule={false} initial={{ starts_at: "2027-01-15T18:00", ends_at: "2027-01-15T20:00" }} />);
    pickZone("Asia/Kolkata");
    expect(screen.queryByRole("button", { name: "Keep the hours" })).toBeNull();
    expect(screen.getByRole("button", { name: "Keep the moment" })).toBeEnabled();
  });

  it("a new place leaves the times alone", () => {
    wrap(<Form zone="Europe/Berlin" initial={{ starts_at: "2027-01-15T18:00", ends_at: "2027-01-15T20:00" }} />);
    type("Location", "Kolkata hall");
    expect(payloadFor(latest)).toMatchObject({ location: "Kolkata hall", timezone_name: "Europe/Berlin", starts_at: "2027-01-15T17:00:00.000Z" });
  });
});

describe.each([["Asia/Kolkata", "2027-01-15T12:30:00.000Z"], ["America/New_York", "2027-01-15T23:00:00.000Z"]])("forms inside an event in %s", (zone, instant) => {
  const inside = (ui: React.ReactElement) => wrap(<EventTimeZone.Provider value={zone}>{ui}</EventTimeZone.Provider>);

  it("invitation expiry", () => {
    inside(<EventInvitesPanel eventId={4} />);
    type("Expires", "2027-01-15T18:00");
    fireEvent.click(screen.getByRole("button", { name: "Create invitation" }));
    expect(create.mock.calls[0][0]).toMatchObject({ expires_at: instant });
  });

  it("promo expiry", () => {
    inside(<EventPromosPanel eventId={4} />);
    type("Promo expiry", "2027-01-15T18:00");
    fireEvent.click(screen.getByRole("button", { name: "Create promo code" }));
    expect(create.mock.calls[0][0]).toMatchObject({ expires_at: instant });
  });

  it("ticket sales window", () => {
    inside(<EventTicketsPanel eventId={4} />);
    type("Ticket name", "Early"); type("Sales start", "2027-01-15T18:00");
    fireEvent.click(screen.getByRole("button", { name: "Add ticket type" }));
    expect(create.mock.calls[0][0]).toMatchObject({ sales_start_at: instant, sales_end_at: null });
  });

  it("website programme", () => {
    const onChange = vi.fn();
    const page = { sections: [], sessions: [{ slug: "a", title: "A", body: "", starts_at: instant, ends_at: "", track: null, room: null, speakers: [], visibility: "draft" }] } as unknown as EventWebsite;
    inside(<EventWebsiteSchedule page={page} target={{ kind: "events", id: 4, makerspaceId: 2 }} onChange={onChange} disabled={false} saved />);
    expect(screen.getByLabelText("Start")).toHaveValue("2027-01-15T18:00");
    type("End", "2027-01-15T18:00");
    expect(onChange.mock.calls[0][0].sessions[0].ends_at).toBe(instant);
  });
});

describe("series", () => {
  let series: SeriesFormValues;
  function Series() {
    const [values, setValues] = useState<SeriesFormValues>({ ...emptySeriesForm, recurrence_timezone: "Europe/Berlin", dtstart_local_time: "18:00",
      ticket_types: [{ name: "Early", amount: "0.00", audience: "public", capacity: 0 }] });
    series = values;
    return <EventSeriesFields values={values} setValues={setValues} />;
  }
  it("types ticket sales on the series clock and asks before another zone moves its dates", () => {
    wrap(<Series />);
    type("Ticket sales start", "2027-01-15T18:00");
    expect(seriesPayload(series).ticket_types?.[0].sales_start_at).toBe("2027-01-15T17:00:00.000Z");
    fireEvent.change(screen.getByLabelText(/^Time zone/), { target: { value: "Asia/Kolkata" } });
    expect(series.recurrence_timezone).toBe("Europe/Berlin");
    fireEvent.click(screen.getByRole("button", { name: "Change time zone" }));
    expect(series.recurrence_timezone).toBe("Asia/Kolkata");
    expect(seriesPayload(series).ticket_types?.[0].sales_start_at).toBe("2027-01-15T12:30:00.000Z");
  });
});

it("offers a zone under today's name, whatever name the browser lists it by", () => {
  expect(timeZoneChoices("Europe/Berlin")).toEqual(expect.arrayContaining(["Asia/Kolkata", "Asia/Kathmandu", "Europe/Kyiv"]));
  expect(timeZoneChoices("Europe/Berlin")).not.toContain("Asia/Calcutta");
  expect(timeZoneChoices("Asia/Calcutta")).toContain("Asia/Calcutta"); // a stored old name stays selected
});

it("an unknown zone is read, and named, as local time", () => {
  wrap(<EventTimeInput label="Closes" timeZone="Mars/Base" value={null} onChange={() => undefined} />);
  expect(screen.getByText("Your local time.")).toBeInTheDocument();
});
