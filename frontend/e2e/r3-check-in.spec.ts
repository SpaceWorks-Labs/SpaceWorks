import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, memberArea, rowsOf } from "./r2";

// Check-in (presence). A member checks in from the API (the browser would ask for a location, and
// the suite never grants one), the staff roster lists them, the member's Home shows the open
// check-in and ends it, and a staff check-in then check-out is the desk path. Nobody is left
// checked in at the end.

type Roster = { account_id: number; display_name: string };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member checks in, staff see them, and the check-in ends", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("presence", "membership");
  const settingsPath = `/admin/makerspaces/${staff.makerspaceId}`;
  const settings = await staff.get<{
    geofence_enabled: boolean; geofence_latitude: string | null;
    geofence_longitude: string | null; geofence_radius_m: number; enabled_features: string[];
  }>(settingsPath);
  const originalFence = {
    geofence_enabled: settings.geofence_enabled, geofence_latitude: settings.geofence_latitude,
    geofence_longitude: settings.geofence_longitude, geofence_radius_m: settings.geofence_radius_m,
  };
  const fenceWasOn = settings.enabled_features.includes("presence.geofence");
  const location = { latitude: 12.9716, longitude: 77.5946, accuracy: 5 };
  const member = await memberApi(request);
  const membership = await staff.membershipOf();
  const base = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
  // A check-in left over from an earlier run would make the start below a conflict.
  await staff.call("POST", `${base}/check-out`, { account_id: membership.user.id }, false);

  try {
    await staff.patch(settingsPath, { geofence_enabled: true, geofence_latitude: location.latitude,
      geofence_longitude: location.longitude, geofence_radius_m: 100 });
    await staff.setFeatures(["presence.geofence"]);
    await test.step("the member checks in for an hour", async () => {
      const started = await member.post<{ active: boolean; status: string }>(`/public/${SEED.slug}/presence-sessions`, {
        duration_minutes: 60, status: "visiting", hide_on_display: false, ...location,
      });
      expect(started.active).toBe(true);
      expect(started.status).toBe("visiting");
    });

    await test.step("the staff roster lists them", async () => {
      const roster = rowsOf(await staff.get<Page<Roster>>(`${base}/current?page=1`));
      expect(roster.some((row) => row.account_id === membership.user.id)).toBe(true);
    });

    await test.step("the member's Home shows the open check-in and ends it", async () => {
      await memberArea(page);
      const presence = page.getByRole("region", { name: "Presence", exact: true });
      await expect(presence.getByRole("heading", { name: "Presence", exact: true })).toBeVisible({ timeout: 15_000 });
      await presence.getByRole("button", { name: "End check-in", exact: true }).click();
      await expect(presence.getByText("You're not checked in.", { exact: true })
        .or(presence.getByText("Your last check-in has ended.", { exact: true }))).toBeVisible();
      await expect.poll(async () => (await member.get<{ active: boolean }>(`/public/${SEED.slug}/presence-sessions/current`)).active).toBe(false);
    });

    await test.step("staff check them in at the desk and out again", async () => {
      const started = await staff.post<{ active: boolean }>(`${base}/check-in`, {
        account_id: membership.user.id, duration_minutes: 60, status: "visiting",
      });
      expect(started.active).toBe(true);
      const out = await staff.post<{ active: boolean }>(`${base}/check-out`, { account_id: membership.user.id });
      expect(out.active).toBe(false);
      const roster = rowsOf(await staff.get<Page<Roster>>(`${base}/current?page=1`));
      expect(roster.some((row) => row.account_id === membership.user.id)).toBe(false);
    });
  } finally {
    await staff.call("POST", `${base}/check-out`, { account_id: membership.user.id }, false);
    if (!fenceWasOn) await staff.setFeatures([], ["presence.geofence"]);
    await staff.patch(settingsPath, originalFence);
  }
});
