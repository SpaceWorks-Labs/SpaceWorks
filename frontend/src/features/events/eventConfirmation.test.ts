import { afterEach, expect, it, vi } from "vitest";
import { saveCalendarBlob } from "./eventCalendar";
import { saveTicketBlob } from "./eventConfirmation";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

it("uses the event filename and leaves object URLs alive for the browser download", () => {
  vi.useFakeTimers();
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:example";
    static revokeObjectURL = revoke;
  });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  saveTicketBlob(new Blob(), "മലയാളം", 42);
  saveCalendarBlob(new Blob(), "Build Weekend", 42);
  expect(names).toEqual(["event-42-ticket.png", "Build-Weekend.ics"]);
  expect(revoke).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1000);
  expect(revoke).toHaveBeenCalledTimes(2);
});
