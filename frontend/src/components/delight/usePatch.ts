import { useSyncExternalStore } from "react";
import { currentTheme, subscribeTheme } from "../../lib/theme";
import { eggsAllowed, useDelight } from "./DelightProvider";

/** The current theme, so only that theme's Patch file is set (and downloaded). */
export function usePatchTheme() {
  return useSyncExternalStore(subscribeTheme, currentTheme, () => "light" as const);
}

/**
 * Whether Patch may show here: delight on (deployment `UI_DELIGHT_ENABLED` and the space's
 * `ui.delight`) and a member or public route. Kiosk, display/TV, check-in, scanner, checkout,
 * payment and staff routes never show Patch (decision 2086's shared blocklist, `eggsAllowed`).
 * Defaults to the window's path for screens that can render outside the router (error pages).
 */
export function usePatchAllowed(pathname = window.location.pathname) {
  const { enabled } = useDelight();
  return enabled && eggsAllowed(pathname);
}
