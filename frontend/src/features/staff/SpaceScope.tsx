import { t } from "@lingui/core/macro";
import { useContext, useMemo, type ReactNode } from "react";

import { LogoLoader } from "../../components/LogoLoader";

import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { StaffListContext } from "./StaffListContext";

/**
 * Open items A19/A20 (role completeness EB2/EB3): a drawer opened from a cross-space list (assigned
 * events, assigned booking resources, organized events) belongs to the event's own space, which is
 * often not the space selected in the console. The space's public bootstrap supplies its switches.
 */
export function useSpaceSwitches(makerspaceId: number, slug: string) {
  const parent = useContext(StaffListContext);
  const bootstrap = useTenantBootstrap(slug, Boolean(slug));
  const same = parent.makerspace?.id === makerspaceId;
  const modules = bootstrap.data?.modules ?? (same ? parent.makerspace?.enabled_modules : undefined) ?? [];
  const features = bootstrap.data?.features ?? (same ? parent.makerspace?.enabled_features : undefined) ?? [];
  const timeZone = bootstrap.data?.makerspace?.timezone ?? (same ? parent.makerspace?.timezone : undefined);
  return { modules, features, timeZone, loading: bootstrap.isLoading };
}

/**
 * Re-scopes the staff list context to the drawer's space so its panels (related activity, linked
 * finance, cross links) render for that space. Actions held in the selected space never carry over to
 * another space; the server decides each section from the person's real authority there.
 */
export function SpaceScope({ makerspaceId, slug, children }: { makerspaceId: number; slug: string; children: ReactNode }) {
  const parent = useContext(StaffListContext);
  const { modules, features, timeZone, loading } = useSpaceSwitches(makerspaceId, slug);
  const same = parent.makerspace?.id === makerspaceId;
  const key = JSON.stringify([modules, features, timeZone]);
  const value = useMemo(() => same && !slug ? parent : {
    ...parent, actions: same ? parent.actions : [],
    makerspace: { id: makerspaceId, enabled_modules: modules, enabled_features: features, timezone: timeZone },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `modules` and `features` are rebuilt arrays each render; `key` is their JSON identity
  }, [parent, same, slug, makerspaceId, key]);
  // Another space's forms wait for its zone: a time typed or defaulted before it arrives would be relabelled and sent
  // as another moment (space-clock-r3 F4).
  if (loading && !same) return <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" />;
  return <StaffListContext.Provider value={value}>{children}</StaffListContext.Provider>;
}
