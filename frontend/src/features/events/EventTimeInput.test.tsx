import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { formInstant, formTime, twiceThatNight } from "./clockChange";
import { EventTimeInput } from "./EventTimeInput";
import { isoToWallTime } from "../../lib/format";

function Host({ start, onIso }: { start: string | null; onIso: (iso: string | null) => void }) {
  const [value, setValue] = useState(start);
  return <EventTimeInput label="Closes" timeZone="Asia/Kolkata" value={value} onChange={iso => { onIso(iso); setValue(iso); }} />;
}

it("reads and shows the event's clock, not the browser's", () => {
  const onIso = vi.fn(); render(<Host start="2026-05-01T10:30:00Z" onIso={onIso} />);
  const input = screen.getByLabelText("Closes") as HTMLInputElement;
  expect(input.value).toBe("2026-05-01T16:00");
  fireEvent.change(input, { target: { value: "2026-05-01T18:00" } });
  expect(onIso).toHaveBeenLastCalledWith("2026-05-01T12:30:00.000Z");
  expect(input.value).toBe("2026-05-01T18:00");
  fireEvent.change(input, { target: { value: "" } });
  expect(onIso).toHaveBeenLastCalledWith(null);
  expect(screen.getByText(/Asia\/Kolkata/)).toBeInTheDocument();
});

it.each([["Europe/Berlin", "2027-10-31T00:30:00.000Z", "2027-10-31T01:30:00.000Z"], ["Australia/Lord_Howe", "2027-04-03T14:45:00.000Z", "2027-04-03T15:15:00.000Z"]])(
  "says which of the two is saved when an hour comes twice in %s", (timeZone, first, second) => {
    expect(twiceThatNight(first, timeZone)).toBe("first");
    expect(twiceThatNight(second, timeZone)).toBe("second");
    expect(twiceThatNight("2027-10-20T10:30:00.000Z", timeZone)).toBeNull();
    expect(formInstant(formTime(second, timeZone), timeZone)).toBe(second);
    expect(formTime(first, timeZone)).toBe(isoToWallTime(first, timeZone));
    render(<EventTimeInput label="Closes" timeZone={timeZone} value={first} onChange={() => undefined} />);
    expect(screen.getByText(/comes twice that night; the first one is saved\./)).toBeInTheDocument();
  });

it("keeps a year that is being typed", () => {
  render(<Host start={null} onIso={() => undefined} />);
  const input = screen.getByLabelText("Closes") as HTMLInputElement;
  fireEvent.change(input, { target: { value: "0002-05-01T18:00" } });
  expect(input.value).toBe("0002-05-01T18:00");
});

it("shows nothing for a missing or broken instant", () => { expect(isoToWallTime(null, "Asia/Kolkata")).toBe(""); expect(isoToWallTime("x")).toBe(""); });
