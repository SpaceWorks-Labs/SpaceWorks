import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";

import {
  addAuthExpiredListener, clearAccessToken, fetchMe, setAccessToken, staffRequest,
  type PasswordLoginResponse, type StaffAuthUser,
} from "../../lib/api";
import { contextForRoute, consoleSessionHref } from "../../lib/api/sessionContext";
import { sendStopsBeforeSignOut } from "../../lib/stopsBeforeSignOut";
import { useTenant } from "../../lib/tenant";
import { accountStatusRefusal, isRetryable } from "../../lib/api/errors";
import { checkSession } from "../auth/sessionCheck";
import { signOut as endSession } from "../auth/signOut";
import { useLiveUpdates } from "../../lib/useLiveUpdates";
import { isMfaChallenge, type MfaChallenge, type MfaCompleted } from "../auth/mfaApi";
import { consoleSpaceIds, isSuperadminUser } from "./consoleAccess";
import { clearOfflineAttendees } from "./offlineAttendeeCleanup";
import { type Makerspace, useStaffGet } from "./panels/shared";
import { type RecoveryState } from "./RecoveryQuarantinePanel";
import {
  persistSelectedMakerspace, persistStaffTab, readStoredMakerspace, staffBasePath, staffMakerspaceSlugFromPath,
  staffTabPath, SUPERADMIN_GLOBAL_TABS, tabFromStaffPath,
} from "./staffTabs";
import { useSuperadminSpaceHint } from "./useSuperadminSpaceHint";
import { tabCarriesSpace, withSpaceHint } from "./spaceAuthority";

/**
 * The console's session (one account per person). A person signs in once (MemberAuthPanel)
 * and the console opens for the spaces where they hold staff roles or a delegated grant;
 * only the platform superadmin signs in separately (`?context=platform`).
 */
export function useConsoleSession(guestOnly: boolean) {
  const tenant = useTenant();
  const queryClient = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const context = contextForRoute(location.pathname, location.search);
  const platform = context === "platform";
  const [restoring, setRestoring] = useState(true);
  const authUser = useQuery<StaffAuthUser | null>({
    queryKey: ["staff", "me"], queryFn: () => fetchMe(context),
    enabled: query => !restoring && Boolean(query.state.data), staleTime: Infinity, retry: false,
  });
  const user = restoring ? null : authUser.data ?? null;
  const setUser = useCallback((value: StaffAuthUser | null) => {
    queryClient.setQueryData<StaffAuthUser | null>(["staff", "me"], value);
  }, [queryClient]);
  const [mfaChallenge, setMfaChallenge] = useState<MfaChallenge>();
  // UX-D: a restricted or suspended person may sign in (decision 361) but every staff call answers a typed 401;
  // without this the console silently dropped back to the sign-in form and the person never learned why.
  const [accountLimited, setAccountLimited] = useState<{ state: "restricted" | "suspended"; detail: string } | null>(null);
  const noteLimited = useCallback((error: unknown) => {
    const state = accountStatusRefusal(error);
    if (state) setAccountLimited({ state, detail: error instanceof Error ? error.message : "" });
    return Boolean(state);
  }, []);
  // An outage is not "signed out" (screens-08-r2 F1): the console says so and asks again, without a sign-in form.
  const [sessionUnknown, setSessionUnknown] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const recheckSession = () => { setSessionUnknown(false); setRestoring(true); setAttempt(count => count + 1); };
  const [selected, setSelectedState] = useState<number | null>(() => readStoredMakerspace(context));
  const [oidcCallback] = useState(() => ["code", "state", "error"].some(key => new URLSearchParams(window.location.search).has(key)));
  const routeMakerspaceSlug = staffMakerspaceSlugFromPath(location.pathname, guestOnly);
  const routeSlugRef = useRef(routeMakerspaceSlug);
  const singleTenantLocked = tenant.mode === "single" && tenant.makerspaceId !== null;
  const setSelected = useCallback((value: number | null) => {
    setSelectedState(value); persistSelectedMakerspace(value, context);
  }, [context]);
  const setTab = useCallback((value: string) => { persistStaffTab(value, context); }, [context]);
  useEffect(() => { routeSlugRef.current = routeMakerspaceSlug; }, [routeMakerspaceSlug]);

  // Bumped whenever a sign-in lands, so a session restore that started earlier cannot undo it.
  const signInEpoch = useRef(0);
  const hydrateUser = useCallback((next: StaffAuthUser) => {
    signInEpoch.current += 1;
    setSessionUnknown(false);
    setUser(next);
    if (tenant.mode === "single" && tenant.makerspaceId !== null) { setSelected(tenant.makerspaceId); return; }
    const saved = readStoredMakerspace(context);
    if (isSuperadminUser(next)) { setSelected(saved); return; }
    const allowed = consoleSpaceIds(next);
    const routed = next.makerspaces.find(item => item.slug === routeSlugRef.current)?.id
      ?? next.staff_roles?.find(entry => entry.makerspace.slug === routeSlugRef.current)?.makerspace.id;
    if (routed !== undefined && allowed.has(routed)) { setSelected(routed); return; }
    // A person with roles in several spaces picks one (MakerspacePicker); one space opens directly.
    setSelected(saved !== null && allowed.has(saved) ? saved : allowed.size === 1 ? [...allowed][0] : null);
  }, [context, setSelected, setUser, tenant.makerspaceId, tenant.mode]);

  useEffect(() => { if (authUser.data) hydrateUser(authUser.data); }, [authUser.data, hydrateUser]);
  // A role grant or change refreshes /auth/me so tabs and capabilities recompute at once.
  // The person's own rights changed: the spaces list carries their unit limit, so it is read again too.
  const refreshAuthUser = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["staff", "me"] });
    void queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
  }, [queryClient]);
  const expireSession = useCallback(() => {
    void clearOfflineAttendees(context);
    setUser(null); setSelected(null); setTab(""); setSessionUnknown(false); queryClient.clear();
  }, [context, queryClient, setSelected, setTab, setUser]);
  useEffect(() => addAuthExpiredListener(expireSession, context), [expireSession, context]);

  useEffect(() => {
    let active = true;
    // Finish a pending provider sign-in before consulting any previous cookie.
    if (oidcCallback) { setUser(null); setSessionUnknown(false); setRestoring(false); return; }
    void (async () => {
      const startedAt = signInEpoch.current;
      const answer = await checkSession(context);
      let unknown = answer === "unknown";
      let next: StaffAuthUser | null = null;
      if (answer === "in") next = await fetchMe(context).catch((error: unknown) => { noteLimited(error); unknown = isRetryable(error); return null; });
      // This restore may have been asked before the person typed their password (the tenant resolving
      // re-runs it). If a sign-in landed while it waited, its answer is stale: clearing the token or the
      // user now would drop a correct sign-in back to the form.
      if (!next && signInEpoch.current !== startedAt) { if (active) setRestoring(false); return; }
      if (!next && !unknown) clearAccessToken(context);
      if (!active) return;
      setSessionUnknown(unknown); // every answer decides, not only the one after Retry (screens-08-r3 F2)
      if (next) hydrateUser(next); else setUser(null);
      setRestoring(false);
    })();
    return () => { active = false; };
  }, [attempt, context, hydrateUser, noteLimited, oidcCallback, setUser]);

  // Only the platform console has its own sign-in; people use the one person sign-in.
  const login = useMutation({
    mutationFn: (payload: { username: string; password: string }) =>
      staffRequest<PasswordLoginResponse<StaffAuthUser> | MfaChallenge>("/auth/login", {
        method: "POST", credentials: "include", body: JSON.stringify(payload),
      }, "platform"),
    onSuccess: data => {
      if (isMfaChallenge(data)) { clearAccessToken(context); setMfaChallenge(data); return; }
      setAccessToken(data.access, context); hydrateUser(data.user);
    },
  });
  const mfaCompleted = (result: MfaCompleted) => { setMfaChallenge(undefined); setAccessToken(result.access, context); hydrateUser(result.user); };
  const personAuthenticated = async () => {
    try { setAccountLimited(null); hydrateUser(await fetchMe(context)); }
    catch (error) { if (!noteLimited(error)) throw error; }
  };

  const makerspaces = useStaffGet<Makerspace[]>(["staff", "makerspaces"], "/admin/makerspaces", Boolean(user) && !user?.must_change_password, "always");
  const recovery = useQuery({
    queryKey: ["deployment-recovery-state"], queryFn: () => staffRequest<RecoveryState>("/recovery"),
    enabled: Boolean(user && isSuperadminUser(user)), retry: false,
  });
  const reachable = useMemo(() => {
    if (!user || isSuperadminUser(user)) return null;
    return consoleSpaceIds(user);
  }, [user]);
  // A person only ever sees the spaces they hold staff authority in, never every community space.
  const consoleMakerspaces = useMemo(() => (makerspaces.data ?? []).filter(item => !reachable || reachable.has(item.id)),
    [makerspaces.data, reachable]);
  const chooseMakerspace = useCallback((id: number | null) => {
    if (singleTenantLocked) return;
    setSelected(id);
    if (id === null) { navigate(staffBasePath(guestOnly)); return; }
    const space = consoleMakerspaces.find(item => item.id === id);
    if (space?.slug && !guestOnly) {
      const currentTab = tabFromStaffPath(location.pathname, guestOnly);
      // The flag lets StaffWorkspace land on the role's home when this tab is not open in the new space (UI-TENANCY P2-2).
      const href = consoleSessionHref(staffTabPath(currentTab, guestOnly, platform ? undefined : space.slug), context);
      // P3-2: the superadmin's URL names the space it now shows, so a reload or a shared link opens the same one.
      navigate(platform && tabCarriesSpace(currentTab, SUPERADMIN_GLOBAL_TABS) ? withSpaceHint(href, space.slug) : href, { state: { spaceSwitch: true } });
    }
  }, [consoleMakerspaces, context, guestOnly, location.pathname, navigate, platform, setSelected, singleTenantLocked]);
  const activeMakerspace = useMemo(() => consoleMakerspaces.find(item => item.id === selected), [consoleMakerspaces, selected]);
  const routeMakerspace = useMemo(() => routeMakerspaceSlug && user
    ? consoleMakerspaces.find(item => item.slug === routeMakerspaceSlug) : undefined, [consoleMakerspaces, routeMakerspaceSlug, user]);
  useEffect(() => {
    if (!singleTenantLocked && routeMakerspace && routeMakerspace.id !== selected) setSelected(routeMakerspace.id);
  }, [routeMakerspace, selected, setSelected, singleTenantLocked]);
  useSuperadminSpaceHint({ context, user, makerspaces: makerspaces.data, selected, setSelected });
  // Live hints for the signed-in console; off when signed out.
  useLiveUpdates(Boolean(user));

  const signOut = async () => {
    // First, while the session may still do it: a pointer light, a microphone or a camera that this console has on.
    await sendStopsBeforeSignOut();
    await endSession(context, { clear: async () => {
      await clearOfflineAttendees(context);
      setUser(null); setSelected(null); setAccountLimited(null); setSessionUnknown(false); queryClient.clear();
    } });
  };

  return {
    accountLimited, recheckSession, sessionUnknown, activeMakerspace, chooseMakerspace, consoleMakerspaces, login, mfaChallenge, setMfaChallenge, mfaCompleted,
    makerspaces, personAuthenticated, platform, queryClient, recovery, refreshAuthUser, restoring, routeMakerspace,
    routeMakerspaceSlug, selected, setTab, setUser, signOut, singleTenantLocked, tenant, user,
  };
}
