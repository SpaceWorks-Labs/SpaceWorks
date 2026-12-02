import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import type { StaffAuthUser } from "../../lib/api";
import type { SessionContext } from "../../lib/api/sessionContext";
import type { Makerspace } from "./panels/shared";
import { SPACE_HINT } from "./spaceAuthority";

/**
 * `/admin/<tab>?context=platform&for_space=<slug>` opens the superadmin's console on that
 * space. The platform URL has no `/m/<slug>` (consoleSessionHref strips it), so this
 * parameter is how a shared or reloaded superadmin link keeps its space (UI-TENANCY P3-2).
 * The older `space=<slug>` links (owner decision #115) and the platform overview's numeric
 * `for_space=<id>` (#183A) are read too and rewritten to the one canonical `for_space=<slug>`.
 * A hint naming no listed space is dropped. Only spaces the server listed for this account
 * (`/admin/makerspaces`) can be selected, so the parameter never widens access.
 */
export function useSuperadminSpaceHint({ context, user, makerspaces, selected, setSelected }: {
  context: SessionContext; user: StaffAuthUser | null; makerspaces?: Makerspace[];
  selected: number | null; setSelected: (id: number | null) => void;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const search = new URLSearchParams(location.search);
  // `for_space` is the collision-free name (the platform overview); `space` stays for older links.
  const hintKey = search.has(SPACE_HINT) ? SPACE_HINT : "space";
  const hint = context === "platform" ? search.get(hintKey) : null;
  const superadmin = Boolean(user && (user.is_superuser || user.role === "superadmin"));
  useEffect(() => {
    if (!hint || !superadmin || !makerspaces) return;
    const space = makerspaces.find(item => item.slug === hint) ?? makerspaces.find(item => String(item.id) === hint);
    if (space && space.id !== selected) setSelected(space.id);
    const query = new URLSearchParams(location.search);
    query.delete("space");
    if (space) query.set(SPACE_HINT, space.slug); else query.delete(SPACE_HINT);
    if (query.toString() !== new URLSearchParams(location.search).toString()) navigate({ search: query.toString() }, { replace: true });
  }, [hint, hintKey, location.search, makerspaces, navigate, selected, setSelected, superadmin]);
}
