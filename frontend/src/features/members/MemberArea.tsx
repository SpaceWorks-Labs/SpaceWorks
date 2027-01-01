import { QueryErrors } from "../../components/ui/QueryErrors";
import { WokuPose } from "../../components/delight/WokuPose";
import { MemberHistoryLinks } from "./MemberHistoryLinks";
import { MemberProfileLinks } from "./MemberProfileLinks";
import { RestrictedPayments, isRestrictedAccount } from "./RestrictedPayments";
import { t } from "@lingui/core/macro";
import { MemberUsagePanel } from "./MemberUsagePanel";
import { MemberIncidentReports } from "../incidents/MemberIncidentReports";
import { MemberSectionNavigation } from "./MemberSectionNavigation";
import { MemberPortalTabs, useHeldWhileLendingOff, useMemberTab } from "./MemberPortalTabs";
import { SupportContact } from "../../components/SupportContact";
import { CenteredCardLayout } from "../../components/layouts";
import { EmptyState, ErrorText, PagePager, StatusPill } from "../../components/ui";
import { MemberScreenLayout } from "./MemberScreenLayout";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { chargesOn } from "../../lib/charges";
import { useCallback, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import type { ArchivedPaymentSummary, MembershipPolicyEnum } from "../../generated/api";
import { bootstrapTenant, expireStaffAuthSession, memberRequest, StructuredApiError } from "../../lib/api";
import { checkSession, sessionUnknownState } from "../auth/sessionCheck";
import { signOut } from "../auth/signOut";
import { FormerMemberCharges, LeftSpacePayments } from "./FormerMemberCharges";
import { isRetryable, isSurfaceOff } from "../../lib/api/errors";
import { MemberAuthPanel } from "./MemberAuthPanel";
import { ChangePasswordGate } from "../staff/ChangePasswordGate";
import { useMemberReturn } from "./useMemberReturn";
import { hasPendingSocialCallback } from "../auth/socialSdk";
import { MemberMachineAccess, MemberNotifications, MemberPhoneVerification, MemberProfilePanel, MyBookings, MyNotificationSettings, PartnerEvents } from "./memberPanels";
import { InvitationRequestForm } from "./InvitationRequestForm";
import { JoinMembershipCta } from "./JoinMembershipCta";
import { PresencePanel } from "../presence/PresencePanel";
import { usePresenceCurrent } from "../presence/api";
import { MemberActivityPanel, type MemberActivity } from "./MemberActivity";
import { MemberDues, MemberHistory, MemberIncludedHours, MemberNotices, MemberTerm } from "./MemberDashboardSections";
import { MemberComingUp } from "./MemberComingUp";
import { MemberAllowances } from "./MemberAllowances";
import { MemberWaitlist } from "./MemberWaitlist";
import { MemberDirectory } from "./MemberDirectory";
import { ShowcaseTabs } from "../showcase/ShowcaseTabs";
import { MakerspaceDiscovery } from "./MakerspaceDiscovery";
import { MemberCardPanel } from "./MemberCardPanel";
import { MemberInstall } from "./MemberInstall";
import { forgetOfflineMemberData } from "./memberCard/offlineCard";
import { MemberReferrals, type ClaimableInvitation } from "./MemberReferrals";
import { MemberPaymentRows, useMemberCheckout } from "./MemberPayments";
import { MemberWaiverCard, type Waiver } from "./MemberWaiverCard";
import { usePaymentHistory } from "./usePaymentHistory";
import { MemberCheckoutReturn } from "./MemberCheckoutReturn";
import { memberPaymentErrorText } from "./memberPaymentErrors";
import { MemberVerifierPanel } from "./MemberVerifierPanel";
import { MemberClaimRedemption } from "./MemberClaimRedemption";
import { hasClaimSession, MemberClaimSession } from "./MemberClaimSession";
import { AdmissionJoinWithPlans } from "./AdmissionJoinWithPlans";
import { MemberAdmission, MemberVouch } from "./MemberAdmission";
import { MemberDetailsPrompt } from "./MemberDetailsPrompt";
import { admissionKeys, publicAdmission, ownAdmission, type AdmissionRequest } from "./membershipAdmissionApi";
import type { CustomAnswers } from "../forms/customFormTypes";
import { MemberEventHistoryLink } from "./MemberEventHistoryLink";
import { MemberShopOrdersLink } from "./shopOrders/MemberShopOrdersLink";
import { usePreferences } from "../notifications/channelsApi";
import { MemberCommunityArea } from "../community/member/MemberCommunityArea";
import { JOIN_ANCHOR } from "../community/member/JoinButton";
import { membershipRoleLabel, membershipStatusLabel } from "./membershipLabels";
import { LogoLoader } from "../../components/LogoLoader";
type Membership = { makerspace: { slug: string; name: string }; membership_status: string; role: string; waiver_acceptance_required: boolean; can_refer: boolean; can_verify: boolean; verified_at: string | null; referrals_enabled: boolean };
type Memberships = { memberships: Membership[]; requests: (Partial<AdmissionRequest> & { makerspace: { id?: number; slug: string; name: string }; state: string; kind: string })[] };
type Invitations = { invitations: ClaimableInvitation[] };
type Profile = { email_verified: boolean; username?: string; must_change_password?: boolean };
type ReferralOutcome = { state: "invited" };
type ClaimOutcome = { id: number; outcome: "active" | "pending_approval" | "awaiting_vouches" | "awaiting_payment" };
function message(error: unknown) {
  if (error instanceof StructuredApiError && error.status === 401) return t`Sign in to manage your membership.`;
  return error instanceof Error ? error.message : t`Unable to complete that action.`;
}
export function MemberArea() {
  const { slug = "" } = useParams();
  return <MemberMakerspaceArea key={slug} slug={slug} />;
}

function MemberMakerspaceArea({ slug }: { slug: string }) {
  const client = useQueryClient();
  const [search] = useSearchParams();
  const [restoring, setRestoring] = useState(true);
  // An identity-provider redirect lands back here: reopen sign-in so its panel finishes the callback.
  const [showSignIn, setShowSignIn] = useState(hasPendingSocialCallback);
  const [hasPartnerEvents, setHasPartnerEvents] = useState(false);
  const [claimSession, setClaimSession] = useState(hasClaimSession);
  const [recheck, setRecheck] = useState<"asking" | "unknown" | null>(null); // the check after a forced password change (screens-08-r3 F3)
  useEffect(() => {
    checkSession("person").then(() => { setClaimSession(hasClaimSession()); return client.invalidateQueries({ queryKey: ["member"] }); }).finally(() => setRestoring(false));
  }, [client]);
  const bootstrap = useQuery({ queryKey: ["member", slug, "bootstrap"], queryFn: () => bootstrapTenant({ slug: slug || undefined }), retry: false });
  const brandStyle = useTenantBranding(bootstrap.data);
  const spaceName = bootstrap.data?.branding?.display_name || bootstrap.data?.makerspace.name || "Space Works";
  const spaceLogo = bootstrap.data?.branding?.logo_url || bootstrap.data?.makerspace.logo_url || undefined;
  const resolvedSlug = slug || bootstrap.data?.makerspace.slug || "";
  const makerspaceId = bootstrap.data?.makerspace.id ?? -1;
  const memberships = useQuery({ queryKey: ["member", "memberships"], queryFn: () => memberRequest<Memberships>("/memberships/me"), enabled: !claimSession && !restoring, retry: false });
  const unauthenticated = memberships.error instanceof StructuredApiError && memberships.error.status === 401;
  // 1.0.0 row 29: "Sign in to borrow" sends `?next=<inventory page>` (the cart is restored from cartHandoff).
  const openSignIn = useCallback(() => setShowSignIn(true), []);
  const { afterSignIn } = useMemberReturn(search, { unauthenticated, signedIn: memberships.isSuccess && !claimSession, openSignIn });
  const membershipRefused = memberships.error instanceof StructuredApiError && [400, 401, 403, 404].includes(memberships.error.status);
  const memberAccess = !claimSession && !memberships.error ? memberships.data : undefined;
  const membership = memberAccess?.memberships.find((row) => row.makerspace.slug === resolvedSlug);
  const requestRecord = memberAccess?.requests.find((row) => row.makerspace.slug === resolvedSlug && ["requested", "awaiting_vouches", "awaiting_payment", "changes_requested", "accepted_awaiting_form", "held"].includes(row.state));
  const latestApplication = memberAccess?.requests.filter((row) => row.makerspace.slug === resolvedSlug).sort((left, right) => (right.id ?? 0) - (left.id ?? 0))[0];
  const requested = Boolean(requestRecord);
  const holding = useHeldWhileLendingOff(makerspaceId, bootstrap.data?.modules, bootstrap.data?.features, Boolean(memberships.data) && !claimSession);
  const activeTab = useMemberTab(bootstrap.data?.modules ?? [], bootstrap.data?.features, holding);
  const membershipModuleOn = (bootstrap.data?.modules ?? []).includes("membership");
  const membershipCharges = chargesOn(bootstrap.data, "membership"); // #184: free membership shows no fee
  // The server derives ties from owned loans/bookings/events as well as memberships.
  const messagingEnabled = makerspaceId >= 0 && Boolean(memberAccess) && !restoring && !claimSession
    && (!membership || membership.membership_status === "active");
  const messaging = usePreferences(makerspaceId, true, messagingEnabled);
  const messagingAllowed = messagingEnabled && messaging.isSuccess;
  const messagingNotApplicable = membership?.membership_status !== "active" && messaging.error instanceof StructuredApiError && messaging.error.status === 404;
  const accountSections = ["profile", "card", "machine-access", "community", "invitations", "channels", "phone"].filter(key => key === "channels"
    ? messagingAllowed
    : key === "phone" ? messagingAllowed || membership?.membership_status === "active"
    : key === "machine-access"
    ? membership?.membership_status === "active" && Boolean(bootstrap.data?.modules.includes("machines"))
    : key === "invitations" ? Boolean(memberAccess && resolvedSlug && makerspaceId >= 0)
      : membershipModuleOn && membership?.membership_status === "active");
  const requestedSection = search.has("state") || search.get("section") === "messaging" ? "channels" : search.get("section");
  const section = activeTab === "account" ? requestedSection && accountSections.includes(requestedSection) ? requestedSection : accountSections[0] || "access"
    : requestedSection || (activeTab === "loans" ? "current" : activeTab === "events" ? "going" : activeTab === "inbox" ? "notices" : "");
  const accountSelfService = Boolean(membershipModuleOn && membership?.membership_status === "active"); // decision 2126: "Cancel renewal" lives there, so no other switch hides the way
  useEffect(() => {
    if (membershipRefused || (memberships.isSuccess && bootstrap.isSuccess && (!membership || membership.membership_status !== "active" || !membershipModuleOn))) forgetOfflineMemberData();
  }, [membershipRefused, memberships.isSuccess, bootstrap.isSuccess, membership, membershipModuleOn]);
  const canApply = !membership || (membershipModuleOn && membership.membership_status === "revoked");
  const canReadApplication = membership?.membership_status !== "revoked" || requested;
  const admission = useQuery({ queryKey: admissionKeys.public(resolvedSlug), queryFn: () => publicAdmission(resolvedSlug), enabled: Boolean(resolvedSlug) && membershipModuleOn && !claimSession, retry: false });
  const ownApplication = useQuery({ queryKey: admissionKeys.own(makerspaceId), queryFn: () => ownAdmission(makerspaceId), enabled: makerspaceId >= 0 && membershipModuleOn && Boolean(latestApplication?.id) && canReadApplication && !claimSession, retry: false });
  const profile = useQuery({ queryKey: ["member", "profile"], queryFn: () => memberRequest<Profile>("/auth/me"), enabled: !claimSession && !restoring && (memberships.isSuccess || memberships.error instanceof StructuredApiError && memberships.error.status === 403), retry: false });
  const invitations = useQuery({ queryKey: ["member", "invitations"], queryFn: () => memberRequest<Invitations>("/memberships/invitations"), enabled: !claimSession && Boolean(memberships.data), retry: false });
  const waiver = useQuery({ queryKey: ["member", resolvedSlug, "waiver"], queryFn: () => memberRequest<Waiver>(`/member/makerspaces/${makerspaceId}/waiver`), enabled: makerspaceId >= 0 && (membership?.membership_status === "active" || Boolean(requestRecord)), retry: false });
  // Presence also admits account-only guests, so it is gated on the module and a signed-in
  // account, not on membership; a non-active (revoked/suspended) membership is refused.
  const presenceOn = Boolean(resolvedSlug && memberAccess && bootstrap.data?.modules.includes("presence")) && (!membership || membership.membership_status === "active");
  const presence = usePresenceCurrent(resolvedSlug, presenceOn);
  const [presenceSheet, setPresenceSheet] = useState(false);
  const activityEnabled = makerspaceId >= 0 && membershipModuleOn && membership?.membership_status === "active";
  const activity = useQuery({ queryKey: ["member", resolvedSlug, "activity"], queryFn: () => memberRequest<MemberActivity>(`/member/makerspaces/${makerspaceId}/activity`), enabled: activityEnabled, retry: false });
  useEffect(() => {
    if (activity.error instanceof StructuredApiError && [400, 401, 403, 404].includes(activity.error.status)) forgetOfflineMemberData();
  }, [activity.error]);
  const memberActivity = activityEnabled && !activity.error ? activity.data : undefined; // Disabled queries retain cached data.
  const payments = usePaymentHistory(makerspaceId, ["member", resolvedSlug, "payments"], makerspaceId >= 0 && !claimSession && !restoring);
  const paymentsNotApplicable = membership?.membership_status !== "active" && payments.error instanceof StructuredApiError && payments.error.status === 403 && payments.error.code === "permission_denied";
  const formerMember = Boolean(membership && membership.membership_status !== "active");
  const { checkout: generatePaymentLink, blockedWebPayments } = useMemberCheckout(makerspaceId, resolvedSlug);
  const paymentRows = unauthenticated || payments.error ? undefined : payments.data?.results?.map(payment =>
    payment.status === "pending" && blockedWebPayments.has(payment.id) ? { ...payment, continue_in_app: true } : payment);
  const archivedPayments = useQuery({ queryKey: ["member", "archived-payments"], queryFn: () => memberRequest<ArchivedPaymentSummary[]>("/member/archived-payments"), enabled: !claimSession && !restoring, retry: false });
  const archivedRemoved = archivedPayments.error instanceof StructuredApiError && archivedPayments.error.status === 404;
  const archivedUnknown = !archivedRemoved && (archivedPayments.isError || (bootstrap.isError && !archivedPayments.data?.length));
  const bootstrapBlocked = bootstrap.isError && !archivedUnknown && !archivedPayments.data?.length;
  const ownBookings = activeTab === "bookings" && !unauthenticated && memberships.isSuccess && Boolean(bootstrap.data?.modules.includes("bookings"));
  const refresh = () => client.invalidateQueries({ queryKey: ["member"] });
  const presencePanel = activeTab === "overview" ? <PresencePanel enabled={presenceOn} slug={resolvedSlug} spaceName={spaceName} member={membership?.membership_status === "active"}
    selfCheckIn={Boolean(bootstrap.data?.makerspace.geofence_enabled)} sheetOpen={presenceSheet} onSheetOpenChange={setPresenceSheet} /> : null;
  const request = useMutation({ mutationFn: ({ answers = {}, ...join }: { answers?: CustomAnswers; plan_id?: number; invite_code?: string }) => memberRequest<{ outcome: string; state: string }>(`/public/${resolvedSlug}/membership-requests`, { method: "POST", body: JSON.stringify({ application_answers: answers, ...join }) }), onSuccess: refresh });
  const accept = useMutation({ mutationFn: () => memberRequest(`/member/makerspaces/${makerspaceId}/waiver/accept`, { method: "POST", body: JSON.stringify({ version: waiver.data?.version }) }), onSuccess: refresh, onError: (error) => error instanceof StructuredApiError && error.status === 409 ? refresh() : undefined });
  const refer = useMutation({ mutationFn: (inviteEmail: string) => memberRequest<ReferralOutcome>(`/member/makerspaces/${makerspaceId}/referrals`, { method: "POST", body: JSON.stringify({ invite_email: inviteEmail }) }), onSuccess: refresh });
  const claim = useMutation({ mutationFn: ({ id, answers }: { id: number; answers: CustomAnswers }) => memberRequest<ClaimOutcome>(`/memberships/invitations/${id}/claim`, { method: "POST", body: JSON.stringify({ application_answers: answers }) }), onSuccess: refresh });
  const spaceInvitations = invitations.data?.invitations.filter((item) => item.makerspace.slug === resolvedSlug && (membershipModuleOn || item.is_staff)) ?? [];
  const overviewJoin = activeTab === "overview" && canApply && !requested && !memberships.isLoading;
  const verifyBeforeJoining = overviewJoin && membershipModuleOn && profile.data?.email_verified === false;
  const showJoin = overviewJoin && !verifyBeforeJoining && !spaceInvitations.length
    && (!memberships.isSuccess || (!invitations.isPending && !profile.isPending));
  const referralAllowed = Boolean(membershipModuleOn && membership?.membership_status === "active" && membership.can_refer && membership.referrals_enabled && admission.data?.join_mode !== "closed");
  const error = bootstrap.error ?? (!unauthenticated ? memberships.error : null) ?? (showJoin && membershipModuleOn && admission.data ? null : request.error); // the join form shows its own refusal
  const policy: MembershipPolicyEnum | undefined = bootstrap.data?.makerspace.membership_policy;
  if (restoring || (!claimSession && memberships.isLoading) || profile.isLoading) return <CenteredCardLayout title={t`Your makerspace access`} body={t`Restoring session...`} primary={{ label: t`Back to home`, href: slug ? `/m/${encodeURIComponent(slug)}` : "/" }} state={{ status: "loading" }} />;
  const afterPasswordChange = () => void checkSession("person").then(async answer => {
    if (answer === "unknown") { setRecheck("unknown"); return; }
    if (answer === "in") await refresh();
    else { await expireStaffAuthSession("person"); client.clear(); setShowSignIn(true); }
    setRecheck(null);
  });
  if (recheck) return <CenteredCardLayout title={t`Your makerspace access`} body={null} primary={{ label: t`Back to home`, href: slug ? `/m/${encodeURIComponent(slug)}` : "/" }}
    state={recheck === "asking" ? { status: "loading" } : sessionUnknownState(() => { setRecheck("asking"); afterPasswordChange(); })} />;
  if (profile.data?.must_change_password) return <ChangePasswordGate username={profile.data.username ?? ""} onChanged={afterPasswordChange} onSignOut={() => { void signOut("person", { clear: () => client.clear(), done: () => setShowSignIn(true) }); }} />;
  if (isRestrictedAccount(memberships.error)) return <RestrictedPayments makerspaceId={makerspaceId} name={spaceName} slug={slug} accessError={memberships.error} />;
  if (claimSession && bootstrap.data) return <div style={brandStyle}><MemberClaimSession slug={resolvedSlug} makerspaceId={makerspaceId} modules={bootstrap.data.modules} geofenceEnabled={bootstrap.data.makerspace.geofence_enabled} name={spaceName} logoUrl={spaceLogo} /></div>;
  if (showSignIn) return <div style={brandStyle}><MemberAuthPanel tenantBrand={bootstrap.data ? { name: spaceName, logo: spaceLogo } : undefined} makerspaceSlug={resolvedSlug} initialMode={search.get("mode") === "signup" ? "signup" : "login"} context={search.get("mode") === "signup" ? <WokuPose pose="welcome" size={96} /> : undefined} onAuthenticated={() => { const target = afterSignIn(); if (target) { window.location.assign(target); return; } setShowSignIn(false); void client.invalidateQueries({ queryKey: ["member"] }); }} /><div className="px-5 pb-5"><SupportContact branding={bootstrap.data?.branding} /></div></div>;
  return <>{<div style={brandStyle}>
    <MemberPortalTabs modules={bootstrap.data?.modules ?? []} features={bootstrap.data?.features} active={activeTab} space={{ id: makerspaceId >= 0 ? makerspaceId : undefined, slug: resolvedSlug }}
      workspace={bootstrap.data ? { name: bootstrap.data.makerspace.name, subtitle: membership ? membershipStatusLabel(membership.membership_status) : t`Member area`,
        avatar: spaceLogo ? { kind: "image", src: spaceLogo } : { kind: "avatar", name: bootstrap.data.makerspace.name, seed: resolvedSlug }, locked: true } : undefined}
      // A signed-out visitor gets a way in, not "Your account" and "Sign out".
      user={unauthenticated ? { name: t`Not signed in`, menu: [{ label: t`Sign in`, onClick: () => setShowSignIn(true) }] }
        : { name: profile.data?.username || t`Your account`, menu: [{ label: t`Account & two-step sign-in`, href: "/mfa" }, { label: t`API access & connected apps`, href: "/account/api-access" }, { label: t`Delete account`, href: `${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/account?section=deletion` }],
        onSignOut: () => { void signOut("person", { clear: () => { forgetOfflineMemberData(); client.clear(); }, done: () => window.location.assign(slug ? `/m/${encodeURIComponent(slug)}/member` : "/member") }); } }}>
    <MemberSectionNavigation>{/* Each failed read has its own Retry (D12). Payments and account channels show their errors inline. */}<QueryErrors queries={[archivedPayments, ...(activeTab === "payments" || paymentsNotApplicable ? [] : [payments]), admission, invitations, waiver, presence, ...(messagingNotApplicable || (activeTab === "account" && messagingEnabled) ? [] : [messaging])].filter(query => !(query.error instanceof StructuredApiError && (query.error.status === 401 || query === archivedPayments && archivedRemoved)))} />
    {activityEnabled && activity.error ? <ErrorText message={message(activity.error)} onRetry={isRetryable(activity.error) && !(activity.error instanceof StructuredApiError && activity.error.status === 429) ? () => void activity.refetch() : undefined} /> : null}
    <MemberScreenLayout tab={activeTab} section={section} hasPartnerEvents={hasPartnerEvents} accountSections={accountSections} accountSelfService={accountSelfService} canRefer={Boolean(membershipModuleOn && membership?.membership_status === "active" && membership.can_refer && membership.referrals_enabled)} member={membership?.membership_status === "active"} status={membership?.membership_status} requested={requested}
      name={bootstrap.data?.makerspace.name || "Space Works"} slug={resolvedSlug} modules={bootstrap.data?.modules ?? []}
      activity={memberActivity} state={bootstrap.isLoading ? { status: "loading" } : bootstrapBlocked ? { status: "error", error: isRetryable(bootstrap.error) ? (t`Couldn't load your makerspace. Try again.`) : (bootstrap.error instanceof Error ? bootstrap.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(bootstrap.error) ? () => void bootstrap.refetch() : undefined } : { status: "ready" }}
      primary={presenceOn && activeTab === "overview" && presence.isSuccess && !presence.data.active ? { label: t`Check in`, onClick: () => setPresenceSheet(true) } : showJoin && membershipModuleOn && admission.data && admission.data.join_mode !== "closed" ? { label: t`Join`, href: "#join-form" } : undefined}>
    {membershipModuleOn && activeTab === "overview" ? <MemberInstall name={bootstrap.data?.branding?.display_name || bootstrap.data?.makerspace.name || "Space Works member"} /> : null}
    {activeTab === "account" && profile.data ? <Link className="desk-button-brand inline-flex" to="/mfa">{t`Manage two-step sign-in`}</Link> : null}
    {archivedPayments.data?.length ? <section className="desk-panel p-5"><h2 className="title-panel">{t`Payments from closed makerspaces`}</h2><p className="mt-1 text-sm text-muted">{t`Receipts and outstanding charges remain available after a makerspace closes.`}</p><Link className="desk-button-brand mt-4 inline-flex" to="/member/archived">{t`View archived payments`}</Link></section> : null}
    {memberAccess && ["overview", "payments"].includes(activeTab) ? <LeftSpacePayments currentSlug={resolvedSlug} memberships={memberAccess.memberships} /> : null}
    {archivedUnknown ? <section className="desk-panel p-5"><h2 className="title-panel">{t`Closed makerspace?`}</h2><p className="mt-1 text-sm text-muted">{t`If a makerspace you belonged to has closed, its receipts and any outstanding charges are still reachable. You may need to sign in there.`}</p><Link className="desk-button-brand mt-4 inline-flex" to="/member/archived">{t`View archived payments`}</Link></section> : null}
    {bootstrap.isLoading ? <LogoLoader label={t`Loading makerspace joining options…`} size={48} className="min-h-16 py-3" /> : null}
    {activeTab === "overview" && policy && canApply && !requested && memberships.isLoading ? <LogoLoader label={t`Checking your sign-in status…`} size={48} className="min-h-16 py-3" /> : null}
    {/* Decision 223: guest passes, day passes, Bring a guest, guardian consent and volunteering. */}
    {activeTab === "overview" && memberAccess && makerspaceId >= 0 ? <MemberCommunityArea makerspaceId={makerspaceId} memberBase={slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"} features={bootstrap.data?.features ?? []} activeMember={membership?.membership_status === "active"} timeZone={bootstrap.data?.makerspace.timezone} /> : null}
    {activeTab === "overview" ? <span id={JOIN_ANCHOR} className="block scroll-mt-24" aria-hidden="true" /> : null}
    {verifyBeforeJoining ? <MemberAuthPanel embedded verifyExistingEmail makerspaceSlug={resolvedSlug} onAuthenticated={refresh} /> : null}
    {showJoin && policy ? membershipModuleOn ? admission.data ? <AdmissionJoinWithPlans key={resolvedSlug} makerspaceId={makerspaceId >= 0 ? makerspaceId : undefined} settings={admission.data} signedIn={Boolean(memberships.data)} pending={request.isPending} error={request.error} onRetry={isRetryable(request.error) && !(request.error instanceof StructuredApiError && request.error.status === 429) && request.variables ? () => request.mutate(request.variables) : undefined} slug={resolvedSlug} showPrice={membershipCharges} onJoin={(answers, join) => { if (!request.isPending) request.mutate({ answers, ...join }); }} onSignIn={() => setShowSignIn(true)} /> : <section className="desk-panel p-5"><p className={admission.isError ? "text-sm text-danger" : "text-sm text-muted"} role={admission.isError ? "alert" : undefined}>{admission.error?.message ?? t`Loading admission conditions…`}</p></section> : <JoinMembershipCta policy={policy} signedIn={Boolean(memberships.data)} pending={request.isPending} onJoin={() => request.mutate({})} onSignIn={() => setShowSignIn(true)} /> : null}
    {showJoin && membershipModuleOn && admission.data?.join_mode !== "closed" && admission.isSuccess && resolvedSlug ? <InvitationRequestForm slug={resolvedSlug} /> : null}
    {activeTab === "overview" && membershipModuleOn && membership?.membership_status === "active" && !claimSession ? <MemberDetailsPrompt makerspaceId={makerspaceId} enabled={Boolean(bootstrap.data?.features?.includes("membership.member_answers"))} /> : null}{activeTab === "overview" && (membershipModuleOn && latestApplication?.id ? <MemberAdmission makerspaceId={makerspaceId} request={ownApplication.data?.id === latestApplication.id && ownApplication.data.state === latestApplication.state ? ownApplication.data : latestApplication as AdmissionRequest} /> : requested ? <section className="desk-panel p-5"><h2 className="title-panel">{t`Membership request sent`}</h2><p className="mt-1 text-sm text-muted">{t`Staff will review your request.`}</p></section> : null)}
    {activeTab === "overview" && canReadApplication && ownApplication.error ? <p className="text-sm text-danger" role="alert">{ownApplication.error.message}</p> : null}
    {unauthenticated && resolvedSlug ? <MemberClaimRedemption slug={resolvedSlug} onRedeemed={() => setClaimSession(true)} /> : null}
    {!membership ? presencePanel : null}{/* An applicant reads the waiver they will be asked to accept. */}{activeTab === "overview" && requestRecord && membership?.membership_status !== "active" && waiver.data?.has_waiver ? <MemberWaiverCard waiver={waiver.data} /> : null}
    {activeTab === "account" && !claimSession ? <nav aria-label={t`Personal account tools`} className="flex flex-wrap gap-3"><Link className="desk-button" to={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/account/saved-details`}>{t`Saved details`}</Link><Link className="desk-button" to={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/account/security-activity`}>{t`Security activity`}</Link>{membership && membershipModuleOn && bootstrap.data?.modules.includes("member_accounts") ? <Link className="desk-button" to={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/your-data`}>{t`Your data`}</Link> : null}</nav> : null}
    {membership ? <>{activeTab === "overview" ? <section className={`desk-panel ${membership.membership_status === "active" ? "border-success" : "border-warn"} p-5`}><h2 className="title-panel">{t`Membership`}</h2><div className="mt-2 flex flex-wrap items-center gap-3"><StatusPill label={membershipStatusLabel(membership.membership_status)} tone={membership.membership_status === "active" ? "success" : "warn"} /><p className="text-sm text-muted">{membership.makerspace.name} · {membershipRoleLabel(membership.role)}</p></div></section> : null}
      {activeTab === "account" && accountSelfService ? <Link className="desk-button-brand inline-flex" to={`${slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"}/account`}>{t`Manage your account`}</Link> : null}
      {activeTab === "overview" && membership.membership_status === "active" && waiver.data?.has_waiver ? <MemberWaiverCard waiver={waiver.data} required={membership.waiver_acceptance_required} pending={accept.isPending} error={accept.error} onAccept={() => accept.mutate()} /> : null}
      {activeTab === "overview" && membershipModuleOn && membership.membership_status === "active" && membership.can_verify ? <MemberVerifierPanel makerspaceId={makerspaceId} /> : null}
      {activeTab === "overview" && membershipModuleOn && membership.membership_status === "active" && admission.data?.vouching ? <MemberVouch makerspaceId={makerspaceId} /> : null}
      {/* The check-in action lives with its status, so it survives on layouts whose header primary is something else. */}
      {presencePanel}
      {/* Notices first: they are the reason to open a dashboard at all. */}
      {(activeTab === "overview" || activeTab === "inbox" && section === "notices") && memberActivity ? <MemberNotices notices={memberActivity.notices} membershipHref={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/account?section=membership`} /> : null}{activeTab === "overview" && memberActivity ? <MemberComingUp timeZone={bootstrap.data?.makerspace.timezone} activity={memberActivity} modules={bootstrap.data?.modules ?? []} memberBase={slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"} /> : null}
      {activeTab === "account" && section === "machine-access" && membership?.membership_status === "active" && (bootstrap.data?.modules ?? []).includes("machines") ? <MemberMachineAccess key={makerspaceId} makerspaceId={makerspaceId} timeZone={bootstrap.data?.makerspace.timezone} /> : null}
      {activeTab === "inbox" && membership.membership_status === "active" && bootstrap.data?.modules.includes("notifications") ? <MemberNotifications makerspaceId={makerspaceId} features={bootstrap.data.features ?? []} /> : null}
      {(["overview", "events", "bookings"].includes(activeTab) && section !== "partners" && !ownBookings || activeTab === "loans" && section !== "history") && memberActivity ? <MemberActivityPanel timeZone={bootstrap.data?.makerspace.timezone} modules={bootstrap.data?.modules ?? []} features={bootstrap.data?.features ?? []} section={activeTab === "overview" ? "overview" : activeTab as "loans" | "bookings" | "events"} activity={memberActivity} eventPeriod={section === "past" ? "past" : "going"} makerspaceId={makerspaceId} makerspaceSlug={resolvedSlug} makerspaceName={spaceName} /> : null}
      {activeTab === "overview" && memberActivity ? <><MemberTerm term={memberActivity.membership_term} membershipHref={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/account?section=membership`} /><MemberIncludedHours rows={memberActivity.included_hours} /><MemberAllowances makerspaceId={makerspaceId} /></> : null}
      {activeTab === "overview" && membershipModuleOn && membership.membership_status === "active" ? <MemberCardPanel compact cardHref={`${slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"}/account-portal?section=card`} makerspaceId={makerspaceId} spaceName={membership.makerspace.name} /> : null}
      {activeTab === "payments" && memberActivity && membershipCharges ? <MemberDues dues={memberActivity.membership_dues} term={memberActivity.membership_term} currency={admission.data?.joining_fee_currency ?? admission.data?.default_plan?.currency} /> : null}
      {activeTab === "loans" && section === "history" && memberActivity ? <MemberHistory loans={memberActivity.loan_history} requests={memberActivity.request_history}
        withdraw={bootstrap.data?.features?.includes("loans.withdrawals") ? { makerspaceId, makerspaceSlug: resolvedSlug } : undefined} /> : null}
      {activeTab === "events" && bootstrap.data?.modules.includes("events") && membership?.membership_status === "active" ? <PartnerEvents makerspaceId={makerspaceId} slug={resolvedSlug} onAvailable={setHasPartnerEvents} visible={section === "partners"} /> : null}
      {activeTab === "account" && membership.membership_status === "active" && makerspaceId >= 0 && membershipModuleOn ? <>{section === "profile" ? <MemberProfilePanel /> : section === "card" ? <MemberCardPanel makerspaceId={makerspaceId} spaceName={membership.makerspace.name} features={bootstrap.data?.features} /> : section === "community" ? <><MemberDirectory makerspaceId={makerspaceId} />{bootstrap.data?.features?.includes("membership.showcase") ? <ShowcaseTabs makerspaceId={makerspaceId} /> : null}</> : null}</> : null}</> : null}
    {activeTab === "overview" && memberAccess && makerspaceId >= 0 ? <MemberUsagePanel key={makerspaceId} makerspaceId={makerspaceId} /> : null}
    {activeTab === "overview" && membership?.membership_status === "active" && makerspaceId >= 0 && bootstrap.data?.features?.includes("safety.incidents") ? <MemberIncidentReports key={makerspaceId} makerspaceId={makerspaceId} /> : null}
    {activeTab === "loans" && section !== "history" && memberAccess && makerspaceId >= 0 && bootstrap.data?.features?.includes("loans.waitlist") ? <MemberWaitlist key={makerspaceId} makerspaceId={makerspaceId} makerspaceSlug={resolvedSlug} timeZone={bootstrap.data.makerspace.timezone} /> : null}
    {activeTab === "account" && section === "channels" && messagingAllowed ? <MyNotificationSettings key={makerspaceId} makerspaceId={makerspaceId} member /> : null}
    {activeTab === "account" && messagingEnabled && messaging.isLoading ? <LogoLoader label={t`Checking notification access…`} size={48} className="min-h-16 py-3" /> : null}
    {activeTab === "account" && messagingEnabled && messaging.error && !messagingNotApplicable ? <div role="alert"><p>{message(messaging.error)}</p>{isRetryable(messaging.error) ? <button className="desk-button" onClick={() => void messaging.refetch()}>{t`Retry notification access`}</button> : null}</div> : null}
    {activeTab === "account" && section === "phone" && (messagingAllowed || membership?.membership_status === "active") ? <MemberPhoneVerification /> : null}
    {activeTab === "overview" && memberships.data ? <MakerspaceDiscovery currentSlug={resolvedSlug} memberships={memberships.data.memberships} requests={memberships.data.requests} /> : null}
    {!unauthenticated && !claimSession ? <MemberCheckoutReturn onPaymentsTab={activeTab === "payments"} /> : null}
    {activeTab === "payments" && formerMember && paymentRows?.length ? <FormerMemberCharges slug={slug} /> : null}
    {activeTab === "payments" && paymentRows?.length ? <section className="desk-panel p-5"><h2 className="title-panel">{t`Payments`}</h2><MemberPaymentRows makerspaceId={makerspaceId} timeZone={bootstrap.data?.makerspace.timezone} refunds morePages={Boolean(payments.data?.next || payments.data?.previous)} owedTotals={memberActivity?.membership_dues?.outstanding_by_currency} payments={paymentRows} checkoutPaymentId={generatePaymentLink.isPending ? generatePaymentLink.variables : undefined} onCheckout={(paymentId) => generatePaymentLink.mutate(paymentId)} /><PagePager {...payments.pager} />{generatePaymentLink.error ? <ErrorText message={isSurfaceOff(generatePaymentLink.error) || (generatePaymentLink.error instanceof StructuredApiError && generatePaymentLink.error.status === 404 && (generatePaymentLink.error.code === "not_found" || !generatePaymentLink.error.code)) ? generatePaymentLink.error.message : memberPaymentErrorText(generatePaymentLink.error)} onRetry={isRetryable(generatePaymentLink.error) && generatePaymentLink.variables !== undefined ? () => generatePaymentLink.mutate(generatePaymentLink.variables!) : undefined} /> : null}</section> : null}
    {((activeTab === "account" && section === "invitations") || (overviewJoin && spaceInvitations.length > 0))
      && memberAccess && resolvedSlug && makerspaceId >= 0 ? <MemberReferrals fromOverview={activeTab === "overview"}
      canRefer={membershipModuleOn && membership?.membership_status === "active" && membership.can_refer}
      referralsEnabled={membershipModuleOn && membership?.membership_status === "active" && membership.referrals_enabled}
      emailVerified={profile.data?.email_verified}
      invitations={spaceInvitations}
      invitationsLoading={invitations.isLoading}
      invitationError={invitations.error instanceof Error ? invitations.error : null}
      onRefer={(email) => refer.isPending ? Promise.reject() : refer.mutateAsync(email)}
      applicationSchema={membershipModuleOn ? admission.data?.application_schema : null}
      admissionMode={membershipModuleOn ? admission.data?.join_mode : undefined}
      onClaim={(id, answers) => { if (!claim.isPending) claim.mutate({ id, answers: answers ?? {} }); }}
      isReferring={refer.isPending}
      claimingId={claim.isPending ? claim.variables.id : null}
      referralError={refer.error instanceof Error ? refer.error : null}
      referralSuccess={refer.data ? t`Referral invitation sent.` : null}
      claimError={claim.error instanceof Error ? claim.error : null}
      claimSuccess={claim.data ? claim.data.outcome === "active" ? t`You are now an active member.` : claim.data.outcome === "awaiting_payment" ? t`Your invitation is awaiting payment before activation.` : claim.data.outcome === "awaiting_vouches" ? t`Your invitation is awaiting member vouches.` : t`Your invitation is waiting for manager approval.` : null}
    /> : null}
    {activeTab === "account" && section === "invitations" && memberAccess && (referralAllowed && refer.error && isRetryable(refer.error) && refer.variables ? <button className="desk-button" type="button" onClick={() => refer.mutate(refer.variables!)}>{t`Retry`}</button> : claim.error && isRetryable(claim.error) && spaceInvitations.some(invitation => invitation.id === claim.variables?.id) ? <button className="desk-button" type="button" onClick={() => claim.mutate(claim.variables!)}>{t`Retry`}</button> : null)}
    {unauthenticated && !showSignIn && policy?.startsWith("invite") ? <p className="text-sm text-muted">{t`Sign in to view memberships or claim an invitation.`}</p> : null}
    {error && !bootstrapBlocked ? <div className="grid justify-items-start gap-2"><p className="text-sm text-danger" role="alert">{message(error)}</p>{isRetryable(error) && !(error instanceof StructuredApiError && error.status === 429) ? <button type="button" className="desk-button" onClick={() => { if (error === request.error && request.variables) request.mutate(request.variables); else for (const query of [bootstrap, memberships]) if (query.error) void query.refetch(); }}>{t`Retry`}</button> : null}</div> : null}
    {memberships.isError && !unauthenticated && !isRetryable(memberships.error) ? <button type="button" className="desk-button-brand" onClick={() => setShowSignIn(true)}>{t`Sign in again`}</button> : null}
    {ownBookings ? <MyBookings slug={resolvedSlug} initialPeriod={search.get("period") === "past" ? "past" : "upcoming"} canReport={(bootstrap.data?.features ?? []).includes("bookings.issue_reporting")} canReportMachines={(bootstrap.data?.features ?? []).includes("machines.issue_reporting")} /> : null}
    {activeTab === "payments" && !unauthenticated && memberships.isSuccess && bootstrap.data?.modules.includes("shop") ? <MemberShopOrdersLink slug={slug} /> : null}
    {!unauthenticated && memberships.isSuccess && bootstrap.data && !claimSession && activeTab === "overview" && membership?.membership_status === "active" ? <MemberProfileLinks slug={slug} modules={bootstrap.data.modules} features={bootstrap.data.features} /> : null}
    {!unauthenticated && memberships.isSuccess && bootstrap.data && !claimSession && activeTab === "overview" ? <MemberHistoryLinks slug={slug} modules={bootstrap.data.modules} features={bootstrap.data.features} eventRoles={memberActivity?.event_roles} holding={holding} /> : null}
    {!unauthenticated && memberships.isSuccess && bootstrap.data?.modules.includes("events") && (activeTab === "events" || activeTab === "overview" && membership?.membership_status !== "active") ? <MemberEventHistoryLink slug={slug} /> : null}
    {unauthenticated ? <button type="button" className="desk-button-brand" onClick={() => setShowSignIn(true)}>{t`Sign in to your account`}</button> : null}
    {["loans", "events", "inbox"].includes(activeTab) && !memberships.isLoading && membership?.membership_status !== "active" ? <p className="text-sm text-muted">{t`An active membership is required to view your activity.`}</p> : null}
    {activeTab === "inbox" && section === "notices" && memberActivity && !memberActivity.notices?.length && !(bootstrap.data?.modules.includes("notifications") && bootstrap.data.features?.includes("notifications.member_inbox")) ? <EmptyState message={t`No notices need your attention.`} /> : null}
    {["loans", "bookings", "events", "inbox"].includes(activeTab) && activity.isLoading ? <LogoLoader label={t`Loading your activity...`} size={48} className="min-h-16 py-3" /> : null}
    {activeTab === "payments" && payments.isLoading ? <LogoLoader label={t`Loading payments...`} size={48} className="min-h-16 py-3" /> : null}
    {activeTab === "payments" && !unauthenticated && (payments.isSuccess || (paymentsNotApplicable && memberAccess)) && !paymentRows?.length ? formerMember ? <FormerMemberCharges slug={slug} empty /> : <EmptyState message={t`Nothing to pay. You are all settled.`} /> : null}
    {activeTab === "payments" && payments.error && !paymentsNotApplicable && !unauthenticated ? <div className="grid justify-items-start gap-2"><p role="alert" className="text-sm text-danger">{message(payments.error)}</p>{isRetryable(payments.error) ? <button type="button" className="desk-button" onClick={() => void payments.refetch()}>{t`Retry`}</button> : null}</div> : null}
    <SupportContact branding={bootstrap.data?.branding} />
    </MemberScreenLayout>
    {/* A failed bootstrap must not strand a signed-out visitor: sign-in and invitation-code claim stay reachable. */}
    {bootstrapBlocked ? <div className="mt-5 grid gap-5">
      {unauthenticated && slug ? <MemberClaimRedemption slug={slug} onRedeemed={() => setClaimSession(true)} /> : null}
      {unauthenticated ? <button type="button" className="desk-button-brand" onClick={() => setShowSignIn(true)}>{t`Sign in to your account`}</button> : null}
      {memberships.isError && !unauthenticated && !isRetryable(memberships.error) ? <button type="button" className="desk-button-brand" onClick={() => setShowSignIn(true)}>{t`Sign in again`}</button> : null}
    </div> : null}
    </MemberSectionNavigation>
    </MemberPortalTabs>
  </div>}</>;
}
