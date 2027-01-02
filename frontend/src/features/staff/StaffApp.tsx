import { t } from "@lingui/core/macro";
import { lazy, Suspense, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { CenteredCardLayout } from "../../components/layouts";
import { Card } from "../../components/ui";
import { onMfaEnrollmentRequired } from "../../lib/api/mfaEnrollment";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { MfaFlow } from "../auth/MfaFlow";
import { sessionUnknownState } from "../auth/sessionCheck";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { ChangePasswordGate } from "./ChangePasswordGate";
import { AccountLimitedPage } from "./AccountLimitedPage";
import { consoleSpaceIds, hasConsoleAccess, isSuperadminUser, mfaGate } from "./consoleAccess";
import { MakerspacePicker } from "./MakerspacePicker";
import { PlatformSignInPanel } from "./PlatformSignInPanel";
import { RecoveryQuarantinePanel } from "./RecoveryQuarantinePanel";
import { StaffAccessDenied } from "./StaffAccessDenied";
import { LogoLoader } from "../../components/LogoLoader";
import { RecoveredAccountReminder } from "./RecoveredAccountReminder";
import { FrontDeskOffScreen, MfaEnrollmentScreen, MfaGraceBanner, NoStaffRoleScreen, SpacesLoadFailedScreen } from "./StaffGateScreens";
import { StaffWorkspace } from "./StaffWorkspace";
import { staffTabPath, SUPERADMIN_GLOBAL_TABS, tabFromStaffPath } from "./staffTabs";
import { useConsoleSession } from "./useConsoleSession";
import { spaceRoleLabel } from "./spaceAuthority";
import { LiveStatus } from "../../components/ui/LiveStatus";

// Lazy: only the superadmin of a one-space server whose space has moved away needs it (screens-01b F1).
const MovedSpacesSection = lazy(() => import("./platformConsole/MovedSpacesSection").then(m => ({ default: m.MovedSpacesSection })));

/** A whole-screen status between sign-in and the console: the shell is not up yet, so this owns the landmark. */
function StaffLoading({ message, restoring = false }: { message: string; restoring?: boolean }) {
  return (
    <main id="main-content" className="grid min-h-dvh min-w-0 place-items-center px-4 sm:px-5">
      <Card className={`w-full max-w-md text-sm font-semibold text-muted ${restoring ? "flex flex-col items-center gap-4 p-8 text-center" : "p-6"}`}>
        <LogoLoader label={message} showLabel className={restoring ? "py-0" : "py-2"} />
      </Card>
    </main>
  );
}

/**
 * The staff console. One account per person: a person signs in once and the console opens
 * for the spaces where they hold a staff role or a delegated grant (several spaces: they
 * pick one). The platform superadmin keeps a separate account and sign-in.
 */
export function StaffApp({ guestOnly = false }: { guestOnly?: boolean }) {
  const location = useLocation();
  const session = useConsoleSession(guestOnly);
  const { activeMakerspace, consoleMakerspaces, makerspaces, queryClient, recovery, selected, singleTenantLocked, tenant, user } = session;
  // The shared enrolment handler (#128 C-1): a staff call refused mid-session swaps the console in place.
  const [enrolmentRequired, setEnrolmentRequired] = useState(false);
  const [changedPasswordFor, setChangedPasswordFor] = useState("");
  const passwordChangedNotice = changedPasswordFor ? t`Password changed. Sign in with your new password.` : undefined;
  useEffect(() => onMfaEnrollmentRequired(() => setEnrolmentRequired(true)), []);
  useEffect(() => { if (user && mfaGate(user) === "none") setEnrolmentRequired(false); }, [user]);
  const memberHref = tenant.mode !== "single" && session.routeMakerspaceSlug ? `/m/${encodeURIComponent(session.routeMakerspaceSlug)}/member` : "/member";
  if (session.restoring) return <StaffLoading message={t`Restoring session...`} restoring />;
  if (!user && session.sessionUnknown) return <CenteredCardLayout title={guestOnly ? t`Front desk` : t`Staff console`} body={null}
    state={sessionUnknownState(session.recheckSession)} primary={{ label: t`Member area`, href: memberHref }} />;
  // MfaFlow is a whole page (CenteredCardLayout owns the main landmark and the h1).
  if (session.mfaChallenge) return <MfaFlow key={session.mfaChallenge.challenge} challenge={session.mfaChallenge} onComplete={session.mfaCompleted} onCancel={() => session.setMfaChallenge(undefined)} />;
  if (!user && session.platform) return <PlatformSignInPanel error={session.login.error?.message} isPending={session.login.isPending} initialUsername={changedPasswordFor} notice={passwordChangedNotice}
    onSubmit={credentials => { setChangedPasswordFor(""); session.login.mutate(credentials); }} />;
  if (!user && session.accountLimited) return <AccountLimitedPage state={session.accountLimited.state} detail={session.accountLimited.detail}
    memberHref={memberHref} onSignOut={() => { void session.signOut(); }} />;
  if (!user) {
    return <MemberAuthPanel eyebrow={guestOnly ? t`Front desk` : t`Staff console`} loginTitle={t`Sign in to the staff console`} makerspaceSlug={session.routeMakerspaceSlug ?? ""}
      onAuthenticated={() => { setChangedPasswordFor(""); void session.personAuthenticated(); }}
      footer={<>{passwordChangedNotice ? <LiveStatus className="text-sm text-success-ink">{passwordChangedNotice}</LiveStatus> : null}
        <a className="text-sm font-semibold underline" href="/admin?context=platform">{t`Platform administrator? Sign in here`}</a></>} />;
  }
  if (user.must_change_password) {
    return <ChangePasswordGate username={user.username} onSignOut={session.signOut} onChanged={() => {
      setChangedPasswordFor(user.username);
      void session.signOut().catch(() => undefined);
    }} />;
  }
  const isSuperadmin = isSuperadminUser(user);
  if (!isSuperadmin && !hasConsoleAccess(user)) return <NoStaffRoleScreen memberHref={memberHref} onSignOut={session.signOut} />;
  const gate = enrolmentRequired ? "required" : mfaGate(user);
  if (gate === "required") return <MfaEnrollmentScreen memberHref={memberHref} onSignOut={session.signOut} />;
  const routeTab = tabFromStaffPath(location.pathname, guestOnly);
  const globalRoute = ["organizations", "organized", "organization-analytics"].includes(routeTab) || (isSuperadmin && SUPERADMIN_GLOBAL_TABS.includes(routeTab))
    || (!isSuperadmin && consoleSpaceIds(user).size === 0);
  if (isSuperadmin && recovery.data?.mode === "quarantined") {
    return <RecoveryQuarantinePanel state={recovery.data} onAcknowledged={(next) => {
      queryClient.setQueryData(["deployment-recovery-state"], next);
      queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    }} />;
  }
  // A failed list is a fault to retry; every branch below would call it "no access", "no spaces" or "no makerspace".
  if (makerspaces.isError && !makerspaces.data && (!globalRoute || (singleTenantLocked && isSuperadmin))) {
    return <SpacesLoadFailedScreen error={makerspaces.error} onRetry={() => { void makerspaces.refetch(); }} onSignOut={session.signOut} />;
  }
  if (singleTenantLocked && makerspaces.isLoading) return <StaffLoading message={t`Checking makerspace access...`} />;
  if (singleTenantLocked && !activeMakerspace && (isSuperadmin || !consoleSpaceIds(user).has(tenant.makerspaceId ?? -1))) {
    return <StaffAccessDenied makerspaceName={tenant.bootstrap?.makerspace.name} onSignOut={session.signOut}
      recovery={isSuperadmin ? <Suspense fallback={null}><MovedSpacesSection hideEmpty /></Suspense> : undefined} />;
  }
  if (!singleTenantLocked && (session.routeMakerspaceSlug || selected !== null) && makerspaces.isLoading) return <StaffLoading message={t`Opening makerspace...`} />;
  if (!singleTenantLocked && session.routeMakerspace && session.routeMakerspace.id !== selected) return <StaffLoading message={t`Opening makerspace...`} />;
  // The superadmin always picks a space; a person only when several are open to them (a grant-only
  // person whose spaces have no console row goes straight to their granted resources).
  if (!singleTenantLocked && !globalRoute && !activeMakerspace && (isSuperadmin || consoleMakerspaces.length > 1)) {
    return <MakerspacePicker makerspaces={consoleMakerspaces} loading={makerspaces.isLoading} username={user.username}
      person={!isSuperadmin} onSelect={session.chooseMakerspace} onSignOut={session.signOut}
      roleFor={isSuperadmin ? undefined : id => spaceRoleLabel(user.makerspaces.find(entry => entry.id === id))} />;
  }
  // #183B: the front-desk console is the `guest_handover` surface; off means it is not there.
  if (guestOnly && activeMakerspace && !(activeMakerspace.enabled_modules ?? []).includes("guest_handover")) {
    return <FrontDeskOffScreen spaceName={activeMakerspace.name} memberHref={memberHref} onSignOut={session.signOut}
      consoleHref={consoleSessionHref(staffTabPath("", false, isSuperadmin ? undefined : activeMakerspace.slug, singleTenantLocked))} />;
  }
  const activeMembership = user.makerspaces.find((item) => item.id === selected);
  // A superadmin holds every action in the space they chose (#115), and none before choosing one.
  const activeActions = isSuperadmin ? (activeMakerspace ? user.superadmin_actions ?? [] : []) : activeMembership?.actions ?? [];
  return <StaffWorkspace activeMakerspace={activeMakerspace} actions={activeActions}
    canConfigureMachineTypes={activeMembership?.can_configure_machine_types ?? isSuperadmin}
    isMachineOnly={activeMembership?.is_machine_only ?? false} guestOnly={guestOnly} isSuperadmin={isSuperadmin}
    makerspaces={isSuperadmin ? makerspaces.data ?? [] : consoleMakerspaces} onAuthRefresh={session.refreshAuthUser} selected={selected}
    setSelected={session.chooseMakerspace} setTab={session.setTab} signOut={session.signOut} singleTenantLocked={singleTenantLocked}
    lockedMakerspaceId={tenant.makerspaceId ?? undefined} user={user}
    notice={gate === "grace" && user.mfa_grace_ends_at ? <MfaGraceBanner endsAt={user.mfa_grace_ends_at} />
      : isSuperadmin && user.mfa_recovery_reminder ? <RecoveredAccountReminder onChanged={session.refreshAuthUser} /> : undefined} />;
}
