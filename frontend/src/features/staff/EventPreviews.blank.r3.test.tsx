/** line-web-04b r3 F5: a preview never misreads an emptied number box. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { EventCreatePreview } from "./EventCreatePreview";
import { emptySeriesForm, EventSeriesFields, type SeriesFormValues } from "./EventSeriesForm";

vi.mock("./useStaffChargesOn", () => ({ useStaffChargesOn: () => false }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

it("an emptied capacity is not shown as unlimited places; a 0 still is", () => {
  const blank = { ...emptySeriesForm, title: "Robot night", capacity: Number.NaN };
  const { rerender } = wrap(<EventCreatePreview values={blank} />);
  expect(screen.queryByText("Unlimited places")).toBeNull();
  expect(screen.queryByText(/NaN/)).toBeNull();
  rerender(<QueryClientProvider client={new QueryClient()}><EventCreatePreview values={{ ...blank, capacity: 0 }} /></QueryClientProvider>);
  expect(screen.getByText("Unlimited places")).toBeVisible();
});

it("an emptied Every box leaves the schedule sentence out instead of 'Every NaN days'", () => {
  function Harness() {
    const [values, setValues] = useState<SeriesFormValues>({ ...emptySeriesForm, frequency: "DAILY", interval: Number.NaN, recurrence_timezone: "UTC", dtstart_local_time: "18:00" });
    return <EventSeriesFields values={values} setValues={setValues} />;
  }
  wrap(<Harness />);
  expect(screen.queryByText(/NaN/)).toBeNull();
  expect(screen.queryByText(/^Every .* at 18:00/)).toBeNull();
});
