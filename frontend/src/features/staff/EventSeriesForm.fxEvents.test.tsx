import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { AudienceOptions } from "./EventAudienceOptions";
import { EventSeriesFields, emptySeriesForm, seriesPayload, valuesForSeries, type SeriesFormValues } from "./EventSeriesForm";
import type { EventSeries } from "./eventSeriesApi";
import { untilLocalDate, untilValue } from "./eventSeriesRecurrence";
import { persistSelectedMakerspace } from "./staffTabs";

// persona-fx-events F1 (a series can end), F8 (weekday boxes, zone select, field errors), F15 (no "members" without Membership).

let latest: SeriesFormValues = emptySeriesForm;
function Harness({ error, initial }: { error?: unknown; initial?: Partial<SeriesFormValues> }) {
  const [values, setValues] = useState<SeriesFormValues>({ ...emptySeriesForm, recurrence_timezone: "Europe/Berlin",
    dtstart_local_date: "2027-03-01", dtstart_local_time: "18:00", ...initial });
  latest = values;
  return <EventSeriesFields values={values} setValues={setValues} error={error} />;
}

function show(ui: React.ReactElement, client = new QueryClient()) {
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

afterEach(() => { persistSelectedMakerspace(null); });

describe("series form schedule (F1, F8)", () => {
  it("ends a four-session course after four dates with COUNT", () => {
    show(<Harness />);
    fireEvent.click(screen.getByLabelText("After a number of dates"));
    fireEvent.change(screen.getByLabelText("Number of dates"), { target: { value: "4" } });
    expect(seriesPayload(latest).recurrence_rule).toBe("FREQ=WEEKLY;INTERVAL=1;COUNT=4");
  });

  it("ends on a date with a UTC UNTIL at the end of that local day", () => {
    show(<Harness />);
    fireEvent.click(screen.getByLabelText("On a date"));
    fireEvent.change(screen.getByLabelText("Last date"), { target: { value: "2027-03-22" } });
    expect(seriesPayload(latest).recurrence_rule).toBe("FREQ=WEEKLY;INTERVAL=1;UNTIL=20270322T225959Z");
    expect(untilLocalDate("20270322T225959Z", "Europe/Berlin")).toBe("2027-03-22");
    expect(untilValue("2027-03-22", "UTC")).toBe("20270322T235959Z");
  });

  it("switching back to Never drops the end, and an untouched stored end is no change", () => {
    const stored = { ...emptySeriesForm, recurrence_timezone: "Europe/Berlin", recurrence_rule: "FREQ=WEEKLY;UNTIL=20270322T225959Z;INTERVAL=1" } as unknown as EventSeries;
    const values = valuesForSeries(stored);
    expect(values.ends).toBe("until");
    expect(seriesPayload(values).recurrence_rule).toBe(stored.recurrence_rule);
    expect(seriesPayload({ ...values, ends: "never" }).recurrence_rule).toBe("FREQ=WEEKLY;INTERVAL=1");
  });

  it("chooses Monday and Wednesday with checkboxes and sends BYDAY=MO,WE", () => {
    show(<Harness />);
    fireEvent.click(screen.getByLabelText("Wednesday"));
    fireEvent.click(screen.getByLabelText("Monday"));
    expect(seriesPayload(latest).recurrence_rule).toBe("FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE");
    fireEvent.click(screen.getByLabelText("Wednesday"));
    expect(seriesPayload(latest).recurrence_rule).toBe("FREQ=WEEKLY;INTERVAL=1;BYDAY=MO");
  });

  it("picks the time zone from a list instead of free text", () => {
    show(<Harness />);
    const zone = screen.getByLabelText(/^Time zone/);
    expect(zone.tagName).toBe("SELECT");
    expect(zone).toHaveValue("Europe/Berlin");
  });

  it("shows the server's recurrence and zone refusals on their own controls", () => {
    const error = new StructuredApiError(400, { recurrence_rule: ["The rule does not produce an occurrence."],
      recurrence_timezone: ["Use a valid IANA timezone name."] });
    show(<Harness error={error} />);
    expect(screen.getByText("The rule does not produce an occurrence.")).toBeVisible();
    expect(screen.getByLabelText("Repeats")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText(/^Time zone/)).toHaveAccessibleDescription(expect.stringContaining("Use a valid IANA timezone name."));
  });
});

describe("audience choices (F15, decision 2150)", () => {
  function options(modules: string[], value = "accounts") {
    const client = new QueryClient();
    client.setQueryData(["staff", "makerspaces"], [{ id: 7, enabled_modules: modules }]);
    persistSelectedMakerspace(7);
    show(<select aria-label="Audience" value={value} onChange={() => undefined}><AudienceOptions value={value} organizationAudienceEnabled={false} /></select>, client);
    return screen.getByLabelText("Audience");
  }

  it("does not offer members while the membership module is off", () => {
    options(["events"]);
    expect(screen.queryByRole("option", { name: "Our members" })).toBeNull();
    expect(screen.getByRole("option", { name: "Anyone with an account" })).toBeInTheDocument();
  });

  it("keeps a stored members value visible but not choosable", () => {
    options(["events"], "members");
    expect(screen.getByRole("option", { name: "Our members" })).toBeDisabled();
  });

  it("offers members with the membership module on", () => {
    options(["events", "membership"]);
    expect(screen.getByRole("option", { name: "Our members" })).toBeEnabled();
  });
});
