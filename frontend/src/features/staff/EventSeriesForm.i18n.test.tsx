import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { EventSeriesFields, emptySeriesForm } from "./EventSeriesForm";

const DAILY = "{interval, plural, one {Every day at {at} ({zone}).} other {Every # days at {at} ({zone}).}}";

it("P6-F7: the cadence sentence is one translatable message with named time and zone", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId(DAILY)]: "{interval, plural, one {Chaque jour à {at} ({zone}).} other {Tous les # jours à {at} ({zone}).}}" } });
  try {
    const values = { ...emptySeriesForm, frequency: "DAILY", interval: 3, recurrence_timezone: "Europe/Paris", dtstart_local_time: "07:30" };
    render(<QueryClientProvider client={new QueryClient()}><EventSeriesFields values={values} setValues={() => undefined} /></QueryClientProvider>);
    expect(screen.getByText("Tous les 3 jours à 07:30 (Europe/Paris).")).toBeInTheDocument();
  } finally { i18n.activate(locale); }
});
