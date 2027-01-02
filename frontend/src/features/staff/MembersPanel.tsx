import { QueryErrors } from "../../components/ui/QueryErrors";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field } from "../../components/ui";
import { PresenceRoster } from "../presence/PresenceRoster";
import { DEFAULT_PRESETS, presenceApi, presenceKeys } from "../presence/api";
import type {
  AdminMembership,
  MembershipListResponse,
  PatchedMembershipCapabilities,
} from "../../generated/api";
import { StructuredApiError, staffRequest } from "../../lib/api";
import { InvitationRequestsSection } from "./InvitationRequestsSection";
import { MembershipPlansSection } from "./MembershipPlansSection";
import { AutoRenewOffWarning } from "./MembershipRenewalFields";
import { MemberTermsDialog } from "./MemberTermsDialog";
import { useUrlListState } from "../../lib/useUrlListState";
import { ListViewControls } from "./ListViewControls";
import { Panel } from "./panels/shared";
import { invalidateRefundViews } from "./refunds/refundsApi";
import { MembershipReasonDialog } from "./MembershipReasonDialog";
import { useCrossLink } from "./crossLinks/staffHref";
import { MembershipPagination } from "./MembershipPagination";
import { MembershipPlanPicker } from "./MembershipPlanPicker";
import { MembershipWaiverPanel } from "./MembershipWaiverPanel";
import { MembershipAdmissionReview } from "./MembershipAdmissionReview";
import { FlowLayout } from "../../components/layouts/FlowLayout";
import { ListLayout } from "../../components/layouts/ListLayout";
import { MemberRow } from "./MemberRow";
import { MemberActivityDrawer } from "./memberActivity/MemberActivityDrawer";
import { listPlans, membershipPlanKeys } from "./membershipPlansApi";
import { activeRosterFilters, ROSTER_FILTER_DEFAULTS, RosterFilters, rosterFilterQuery } from "./memberActivity/RosterFilters";
import { MembershipLifecycleTab, lifecycleTabs } from "./membershipLifecycle/MembershipLifecycleTabs";
import { CommunityMemberTab, communityMemberTabs } from "../community/staff/CommunityMemberTabs";
import { BulkDecideBar } from "./membershipLifecycle/BulkDecideBar";
import { FinancialYearSetting } from "./membershipLifecycle/FinancialYearSetting";
import { assignableRoles, type MembershipRoles } from "./panels/roleSets";
import type { StaffRole } from "./panels/rolesApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useMembershipApplications } from "./membershipLifecycle/membershipApplications";
import { ApplicationFilters } from "./membershipLifecycle/ApplicationFilters";
import { useStepBackPage } from "../../lib/useStepBackPage";

type RosterMember = AdminMembership & MembershipRoles;
type RosterResponse = Omit<MembershipListResponse, "results"> & { results: RosterMember[] };

export const membershipErrorText = (error: unknown) =>
  error instanceof StructuredApiError ? error.detail ?? error.message : t`Unable to update membership.`;

// `membership` gates the COMMUNITY side only. The staff roster, role assignment and
// revoke are core RBAC state and are never gated -- gating them would let a makerspace
// lock itself out of its own administration (plan A7). So the module hides exactly the
// surfaces the backend refuses: the request queue and verification/referral capabilities.
// Waiver management and witnessed acceptance are core liability controls. Invitation stays,
// because a STAFF invitation keeps working with
// the module off (`invite_membership` discriminates on the role's granted actions).
export function MembersPanel({ makerspaceId, membershipEnabled, presenceEnabled = false, machinesEnabled = false, canManageMakerspace = true, canViewFinance = false, canRecordPayment = false, actorActions, isSuperadmin, onAuthRefresh, enabledFeatures = [], makerspaceSlug = "", currentUserId }: { makerspaceId: number; membershipEnabled: boolean; presenceEnabled?: boolean; machinesEnabled?: boolean; canManageMakerspace?: boolean; canViewFinance?: boolean; canRecordPayment?: boolean; actorActions: string[]; isSuperadmin: boolean; onAuthRefresh: () => void; enabledFeatures?: string[]; makerspaceSlug?: string; currentUserId?: number }) {
  const client = useQueryClient();
  const link = useCrossLink();
  const [params, setParams] = useSearchParams();
  const requestedSection = params.get("section") ?? "members";
  // Decision 223: Guests, Minors and Volunteering sit beside the lifecycle tabs, each behind its capability.
  const lifecycle = [...lifecycleTabs(enabledFeatures, membershipEnabled), ...communityMemberTabs(enabledFeatures, membershipEnabled)];
  const availableSections = ["members", "requests", ...(presenceEnabled ? ["presence"] : []), ...(membershipEnabled && canManageMakerspace ? ["plans"] : []), ...(canManageMakerspace ? ["waivers"] : []), ...lifecycle.map((item) => item.key)];
  const tab = availableSections.includes(requestedSection) ? requestedSection : "members";
  const setTab = (section: string) => { const next = new URLSearchParams(params); next.set("section", section); setParams(next, { replace: true }); };
  const [inviteOpen, setInviteOpen] = useState(false);
  const key = ["members", makerspaceId];
  const list = useUrlListState({ id: "", q: "", ...ROSTER_FILTER_DEFAULTS, ordering: "user__username", page: "1", requestPage: "1", requestState: "", requestOrdering: "-created_at", requestQ: "", requestId: "" });
  const rosterFilters = Object.fromEntries(Object.keys(ROSTER_FILTER_DEFAULTS).map(key => [key, list.values[key as keyof typeof list.values]])) as typeof ROSTER_FILTER_DEFAULTS;
  const rosterPage = list.page;
  const setRosterPage = list.setPage;
  const requestPage = Number(list.values.requestPage);
  const setRequestPage = (page: number) => list.setPage(page, "requestPage");
  const [planId, setPlanId] = useState<number | null>(null);
  const [decision, setDecision] = useState<{ id: number; kind: "member" | "request"; title: string } | null>(null);
  // DEEP-UX-3: search is debounced, and the key holds only the roster's own params (not the request tab's).
  const rosterSearch = useDebouncedValue(list.values.q.trim(), 300);
  const rosterQuery = new URLSearchParams([...rosterFilterQuery(rosterFilters), ["q", rosterSearch], ["ordering", list.values.ordering], ["id", list.values.id]]).toString();
  const roster = useQuery({
    queryKey: [...key, "roster", rosterPage, rosterQuery],
    queryFn: () => staffRequest<RosterResponse>(`/admin/memberships?makerspace_id=${makerspaceId}&page=${rosterPage}&${rosterQuery}`),
    // The rows of the last search stay while the next one loads, so the search field is never replaced by a loader.
    placeholderData: keepPreviousData,
  });
  const leavingRosterPage = useStepBackPage(roster, rosterPage, page => list.replacePage(page));
  // DEEP-UX-3: the application queue is the shared hook (also read by the Requests hub). Not gated on the
  // module: with it off the backend still lists STAFF invitations (and only those), which staff must action.
  const requestSearch = useDebouncedValue(list.values.requestQ.trim(), 300);
  const requests = useMembershipApplications(makerspaceId, { page: requestPage, state: list.values.requestState,
    ordering: list.values.requestOrdering, q: requestSearch, id: list.values.requestId });
  const leavingRequestPage = useStepBackPage(requests, requestPage, page => list.replacePage(page, "requestPage"));
  // Module off: no presence tab, no request. Page 1 is shared with the roster tab's own query.
  const presence = useQuery({ queryKey: presenceKeys.roster(makerspaceId, 1), queryFn: () => presenceApi.roster(makerspaceId, 1), enabled: presenceEnabled });
  const presencePolicy = useQuery({ queryKey: ["makerspace-settings", makerspaceId],
    queryFn: () => staffRequest<{ presence_preset_minutes: number[] }>(`/admin/makerspaces/${makerspaceId}`), enabled: presenceEnabled });
  const configuredPresets = presencePolicy.data?.presence_preset_minutes;
  const plans = useQuery({ queryKey: membershipPlanKeys.plans(makerspaceId), queryFn: () => listPlans(makerspaceId), enabled: membershipEnabled && canManageMakerspace });
  const roles = useQuery({ queryKey: [...key, "roles"], queryFn: () => staffRequest<StaffRole[]>(`/admin/makerspaces/${makerspaceId}/roles`) });
  const grantableRoles = assignableRoles(roles.data ?? [], actorActions, isSuperadmin);
  const memberRole = grantableRoles.find(role => role.slug === "member");
  const [roleId, setRoleId] = useState<number | null>(null);
  // What the dropdown SHOWS: the first role until staff pick another. Approve and Invite
  // must post this, not `roleId` -- that stays null until a change event, so with one role
  // (or the default left alone) both used to send `role_id: null` and fail.
  const selectedRole = (grantableRoles.some((role) => role.id === roleId) ? roleId : grantableRoles[0]?.id) ?? null;
  const [inviteEmail, setInviteEmail] = useState("");
  const [termsMember, setTermsMember] = useState<AdminMembership | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const refreshDecision = () => {
    invalidateRefundViews(client, makerspaceId);
    for (const queryKey of [["presence", "staff", makerspaceId, "roster"], ["member-cards", makerspaceId],
      ["membership-terms"], ["member-activity", makerspaceId], ["included-hours", makerspaceId]]) {
      void client.invalidateQueries({ queryKey });
    }
    return refresh();
  };
  const decisionSaved = () => { setDecision(null); void refreshDecision(); };
  const revoke = useMutation({ mutationFn: ({ id, reason }: { id: number; reason: string }) => staffRequest(`/admin/memberships/${id}/revoke`, { method: "POST", body: JSON.stringify({ reason }) }), onSuccess: decisionSaved });
  const revokeRequest = useMutation({ mutationFn: ({ id, reason }: { id: number; reason: string }) => staffRequest(`/admin/membership-requests/${id}/revoke`, { method: "POST", body: JSON.stringify({ reason }) }), onSuccess: decisionSaved });
  const approve = useMutation({ mutationFn: (id: number) => staffRequest(`/admin/membership-requests/${id}/approve`, { method: "POST", body: JSON.stringify({ role_id: memberRole?.id, ...(membershipEnabled && planId ? { plan_id: planId } : {}) }) }), onSuccess: refreshDecision });
  const capabilities = useMutation({
    mutationFn: ({ id, next }: { id: number; next: PatchedMembershipCapabilities }) =>
      staffRequest<AdminMembership>(`/admin/memberships/${id}/capabilities`, {
        method: "PATCH",
        body: JSON.stringify(next),
      }),
    onSuccess: refresh,
  });
  const verify = useMutation({
    mutationFn: ({ id, verified }: { id: number; verified: boolean }) =>
      staffRequest<AdminMembership>(`/admin/memberships/${id}/${verified ? "verify" : "unverify"}`, {
        method: "POST",
      }),
    onSuccess: refresh,
  });
  const invite = useMutation({ mutationFn: () => staffRequest(`/admin/makerspace/${makerspaceId}/membership-invitations`, { method: "POST", body: JSON.stringify({ invite_email: inviteEmail, role_id: selectedRole }) }), onSuccess: () => { setInviteEmail(""); refresh(); } });
  const witnessWaiver = useMutation({ mutationFn: (id: number) => staffRequest(`/admin/memberships/${id}/waiver/witness`, { method: "POST", body: JSON.stringify({}) }), onSuccess: refresh });
  // The invite and reason dialogs show their own refusals; what was pressed in the list is answered above the list (F21).
  const error = approve.error ?? capabilities.error ?? verify.error ?? witnessWaiver.error;
  // One member's refused change belongs to that member only (F17).
  const memberError = (id: number) => {
    const failed = capabilities.variables?.id === id && capabilities.error || verify.variables?.id === id && verify.error;
    return failed ? membershipErrorText(failed) : undefined;
  };
  const rosterRows = roster.data?.results ?? [];
  const requestRows = requests.data?.results ?? [];
  const activeQuery = tab === "requests" ? requests : roster;
  // The presence tab owns its loading/error states inside PresenceRoster.
  const leavingPage = tab === "requests" ? leavingRequestPage : leavingRosterPage;
  // A filtered number is not the number of members or requests, so the tab and the figure go without one (F35).
  const rosterFiltered = Boolean(rosterSearch || list.values.id || activeRosterFilters(rosterFilters));
  const requestsFiltered = Boolean(requestSearch || list.values.requestState || list.values.requestId);
  const memberCount = rosterFiltered ? undefined : roster.data?.count ?? 0;
  const requestCount = requestsFiltered ? undefined : requests.data?.count ?? 0;
  const querySection = ["members", "requests"].includes(tab);

  const sectionTabs = [
      { key: "members", label: t`Members`, href: "#members", count: memberCount },
      { key: "requests", label: membershipEnabled ? t`Requests` : t`Invitations`, href: "#requests", count: requestCount },
      ...(presenceEnabled ? [{ key: "presence", label: t`Present now`, href: "#presence", count: presence.data?.count ?? 0 }] : []),
      ...(membershipEnabled && canManageMakerspace ? [{ key: "plans", label: t`Plans`, href: "#plans" }] : []),
      ...(canManageMakerspace ? [{ key: "waivers", label: t`Waivers`, href: "#waivers" }] : []),
      ...lifecycle,
    ];
  return <><QueryErrors queries={[...(tab === "requests" ? [] : [requests]), presence, ...(tab === "presence" ? [] : [presencePolicy]), plans, roles]} />{<ListLayout state={{ status: querySection && (activeQuery.isLoading || leavingPage) ? "loading" : querySection && activeQuery.isError ? "error" : "ready", error: isRetryable(activeQuery.error) ? (tab === "requests" ? t`Couldn't load requests. Try again.` : t`Couldn't load members. Try again.`) : (activeQuery.error instanceof Error ? activeQuery.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(activeQuery.error) ? () => { void activeQuery.refetch(); } : undefined }}
    tabs={sectionTabs} activeTab={tab} onTabChange={setTab}
    header={{ title: t`Members`, subtitle: t`Membership, permissions and the people making things here.`, primary: { label: t`Invite member`, onClick: () => setInviteOpen(true) } }}
    stats={[...(memberCount === undefined ? [] : [{ label: t`Members`, value: memberCount }]), ...(requestCount === undefined ? [] : [{ label: membershipEnabled ? t`Membership requests` : t`Invitations`, value: requestCount }]), ...(presenceEnabled ? [{ label: t`Currently present`, value: presence.data?.count ?? 0 }] : [])]}
    empty={{ message: t`No members yet. Invite someone to your space.` }}
    filters={tab === "members" ? { toolbar: <ListViewControls state={list} makerspaceId={makerspaceId} entity="members" sorts={[["user__username", t`Username`], ["-user__username", t`Username descending`], ["status", t`Status`], ["-created_at", t`Newest members`], ["created_at", t`Oldest members`]]} searchLabel={t`Search by name or email`} activeCount={activeRosterFilters(rosterFilters)} controls={<RosterFilters values={rosterFilters} roles={roles.data ?? []} plans={plans.data ?? []} onChange={list.setFilter} />} /> }
      : tab === "requests" ? { toolbar: <ApplicationFilters list={list} membershipEnabled={membershipEnabled} /> } : undefined}
    body={{ kind: "rows", rows: <>
    {error ? <p className="text-sm text-danger" role="alert">{membershipErrorText(error)}</p> : null}
    {tab === "members" ? <section aria-label={t`Member roster`} className="grid gap-3">
      {membershipEnabled && canManageMakerspace ? <AutoRenewOffWarning features={enabledFeatures} /> : null}
      <p className="mb-4 text-sm text-muted">{t`Membership, referral and verification delegation, waiver compliance, and active presence for this makerspace.`}</p>
      {rosterRows.map((row) => <MemberRow
        key={row.id}
        makerspaceId={makerspaceId}
        member={row}
        roles={grantableRoles}
        onAuthRefresh={onAuthRefresh}
        canManageMakerspace={canManageMakerspace}
        canViewFinance={canViewFinance}
        canRecordPayment={canRecordPayment}
        error={memberError(row.id)}
        onClosed={() => { capabilities.reset(); verify.reset(); }}
        changingCapabilities={capabilities.isPending}
        changingVerification={verify.isPending}
        changingWitness={witnessWaiver.isPending}
        membershipEnabled={membershipEnabled}
        onCapability={(next) => capabilities.mutate({ id: row.id, next })}
        onVerify={() => verify.mutate({ id: row.id, verified: !row.verified_at })}
        onWitness={() => witnessWaiver.mutate(row.id)}
        onRevoke={() => { revoke.reset(); setDecision({ id: row.id, kind: "member", title: t`Revoke ${ph({ userDisplayName: row.user.display_name || row.user.username })}` }); }}
        onTerms={() => setTermsMember(row)}
      />)}
      {roster.isSuccess && !rosterRows.length ? <EmptyState message={t`No members on this page. Invite someone or try another filter.`} /> : null}
      <MembershipPagination label="members" page={rosterPage} count={roster.data?.count} next={roster.data?.next} previous={roster.data?.previous} fetching={roster.isFetching} onPage={setRosterPage} />
    </section> : null}
    {tab === "requests" ? <Panel title={membershipEnabled ? t`Membership requests` : t`Invitations`}>
      {memberRole ? <p className="text-sm text-muted">{t`Approve as ${ph({ memberRoleName: memberRole.name })}`}</p> : null}
      {roles.isError ? <p role="alert" className="text-sm text-danger">{membershipErrorText(roles.error)}</p> : null}
      {membershipEnabled ? <MembershipPlanPicker makerspaceId={makerspaceId} value={planId} onChange={setPlanId} /> : null}
      {membershipEnabled && enabledFeatures.includes("membership.admission_tools") ? <BulkDecideBar makerspaceId={makerspaceId} rows={requestRows} onDone={refresh} /> : null}
      {requestRows.map((row) => <MembershipAdmissionReview key={row.id} row={row} makerspaceId={makerspaceId}
        manageable={canManageMakerspace || !row.assigned_role || Boolean(roles.data?.some((role) => role.id === row.assigned_role?.id))}
        canViewFinance={canViewFinance} canRecordPayment={canRecordPayment || canManageMakerspace} canWaive={canManageMakerspace}
        approvePending={approve.isPending} declinePending={revokeRequest.isPending} selectedRole={memberRole?.id ?? null}
        askChanges={membershipEnabled && enabledFeatures.includes("membership.ask_changes")} onChanged={refresh}
        holdRequests={membershipEnabled && enabledFeatures.includes("membership.hold_requests")}
        onApprove={() => approve.mutate(row.id)} onDecline={() => { revokeRequest.reset(); setDecision({ id: row.id, kind: "request", title: row.state === "invited" ? t`Cancel invitation` : t`Decline membership request` }); }} />)}
      {requests.isLoading ? <LogoLoader label={t`Loading requests…`} size={48} className="min-h-16 py-3" /> : null}
      {requests.isError ? <p role="alert" className="text-sm text-danger">{membershipErrorText(requests.error)}</p> : null}
      {requests.isSuccess && !requestRows.length ? <p className="text-sm text-muted">{requestSearch || list.values.requestState ? t`No applications match. Try another stage or search.` : t`No membership requests yet. New applications and invitations appear here.`}</p> : null}
      <MembershipPagination label="requests" page={requestPage} count={requests.data?.count} next={requests.data?.next} previous={requests.data?.previous} fetching={requests.isFetching} onPage={setRequestPage} /></Panel> : null}
    {membershipEnabled && tab === "requests" ? <InvitationRequestsSection makerspaceId={makerspaceId} roles={grantableRoles} /> : null}
    {membershipEnabled && canManageMakerspace && tab === "plans" ? <><FinancialYearSetting makerspaceId={makerspaceId} canEdit={canManageMakerspace} /><MembershipPlansSection makerspaceId={makerspaceId} features={enabledFeatures} /></> : null}
    {presenceEnabled && tab === "presence" ? presencePolicy.isSuccess
      ? <PresenceRoster makerspaceId={makerspaceId} presets={configuredPresets?.length ? configuredPresets : DEFAULT_PRESETS} />
      : presencePolicy.isError ? <p role="alert">{isRetryable(presencePolicy.error) ? t`Couldn't load check-in durations. ` : (presencePolicy.error instanceof Error ? presencePolicy.error.message : t`This content is no longer available for your access.`)}{isRetryable(presencePolicy.error) ? <button type="button" onClick={() => { void presencePolicy.refetch(); }}>{t`Try again`}</button> : null}</p>
      : <LogoLoader label={t`Loading check-in durations…`} size={48} className="min-h-16 py-3" /> : null}
    {canManageMakerspace && tab === "waivers" ? <MembershipWaiverPanel makerspaceId={makerspaceId} /> : null}
    {communityMemberTabs(enabledFeatures, membershipEnabled).some((item) => item.key === tab) ? <CommunityMemberTab tab={tab} makerspaceId={makerspaceId} features={enabledFeatures} canManageMakerspace={canManageMakerspace} slug={makerspaceSlug} currentUserId={currentUserId}
      minorId={Number(params.get("minor")) || null} onAllMinors={() => { const next = new URLSearchParams(params); next.delete("minor"); setParams(next, { replace: true }); }} /> : null}
    {lifecycle.some((item) => item.key === tab) ? <MembershipLifecycleTab tab={tab} makerspaceId={makerspaceId} slug={makerspaceSlug} features={enabledFeatures} canManageMakerspace={canManageMakerspace} standing={params.get("standing") ?? ""} canManageUnits={isSuperadmin || actorActions.includes("manage_member_units")} canManageCards={isSuperadmin || actorActions.includes("manage_member_cards")} canGrantMachineAccess={machinesEnabled && (isSuperadmin || actorActions.includes("manage_machines"))} /> : null}
  </> }} detail={<>
    <MemberActivityDrawer makerspaceId={makerspaceId} />
    <FlowLayout presentation="dialog" open={inviteOpen} title={t`Invite member`} state={{ status: "ready" }} steps={[{ key: "invite", label: t`Invitation`, state: "current" }]} current="invite" onCancel={() => setInviteOpen(false)}
      footer={{ next: { label: t`Invite`, pending: invite.isPending, disabled: !inviteEmail || !selectedRole, disabledReason: t`Enter an email and choose a role.`, onClick: () => invite.mutate(undefined, { onSuccess: () => setInviteOpen(false) }) } }}
      work={<div className="grid gap-4"><Field label={t`Invite role`}><select className="desk-input max-w-full" value={selectedRole ?? ""} onChange={event => setRoleId(Number(event.target.value))}>{grantableRoles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}</select></Field><Field label={t`Invite email`} hint={t({ id: "members.invite.acceptHint", message: "We send an invitation. The person joins when they accept it." })}><input className="desk-input" type="email" value={inviteEmail} onChange={event => setInviteEmail(event.target.value)} /></Field>{invite.error ? <p role="alert" className="text-danger">{membershipErrorText(invite.error)}</p> : null}</div>} />
    {decision ? <MembershipReasonDialog key={`${decision.kind}-${decision.id}`} title={decision.title} paymentsHref={((decision.kind === "member" ? revoke.error : revokeRequest.error) as { code?: string } | null)?.code === "membership_payment_being_checked" ? link("payments") : undefined} pending={revoke.isPending || revokeRequest.isPending} error={(decision.kind === "member" ? revoke.error : revokeRequest.error) ? membershipErrorText(decision.kind === "member" ? revoke.error : revokeRequest.error) : null} onClose={() => setDecision(null)} onConfirm={(reason) => (decision.kind === "member" ? revoke : revokeRequest).mutate({ id: decision.id, reason })} /> : null}
    {termsMember ? <MemberTermsDialog key={termsMember.id} makerspaceId={makerspaceId} features={enabledFeatures} membershipId={termsMember.id} userId={termsMember.user.id} memberName={termsMember.user.display_name || termsMember.user.username} onClose={() => setTermsMember(null)} /> : null}
  </>} />}</>;
}
