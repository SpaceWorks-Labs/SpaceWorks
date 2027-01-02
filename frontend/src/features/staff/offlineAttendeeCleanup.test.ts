import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts, toastStore } from "../../components/ui/toastStore";
import { wipeOfflineScopes } from "./eventCheckInOfflineStore";
import { clearOfflineAttendees } from "./offlineAttendeeCleanup";

vi.mock("./eventCheckInOfflineStore", () => ({ wipeOfflineScopes: vi.fn() }));
beforeEach(() => { clearToasts(); vi.mocked(wipeOfflineScopes).mockReset(); });

// screens-01b-r3 F2: the failure used to be dropped, so nobody knew that the names were still there.
it("says once that names are still on the device, and never holds up the sign-out", async () => {
  vi.mocked(wipeOfflineScopes).mockRejectedValue(new DOMException("full", "QuotaExceededError"));
  await clearOfflineAttendees("person");
  await clearOfflineAttendees("person");
  expect(toastStore.snapshot()).toHaveLength(1);
  expect(toastStore.snapshot()[0]).toMatchObject({ tone: "error", message: expect.stringMatching(/^Attendee names from offline check-in are still on this device/) });
});
it("says nothing when the names are gone", async () => {
  vi.mocked(wipeOfflineScopes).mockResolvedValue(undefined);
  await clearOfflineAttendees("person");
  expect(wipeOfflineScopes).toHaveBeenCalledWith("session:person:");
  expect(toastStore.snapshot()).toHaveLength(0);
});
