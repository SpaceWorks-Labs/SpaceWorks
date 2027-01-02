import { useSyncExternalStore } from "react";
import { currentTheme, subscribeTheme } from "../../lib/theme";
import { eggsAllowed, useDelight } from "./DelightProvider";

/** The current theme, so only that theme's Woku file is set (and downloaded). */
export function useWokuTheme() {
  return useSyncExternalStore(subscribeTheme, currentTheme, () => "light" as const);
}

/**
 * Whether Woku may show here: delight on (deployment `UI_DELIGHT_ENABLED` and the space's
 * `ui.delight`) and a member or public route. Kiosk, display/TV, check-in, scanner, checkout,
 * payment and staff routes never show Woku (decision 2086's shared blocklist, `eggsAllowed`).
 * Defaults to the window's path for screens that can render outside the router (error pages).
 */
export function useWokuAllowed(pathname = window.location.pathname) {
  const { enabled } = useDelight();
  return enabled && eggsAllowed(pathname);
}
