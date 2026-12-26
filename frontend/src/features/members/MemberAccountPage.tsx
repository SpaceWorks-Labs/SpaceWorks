import { MemberHistoryLinks } from "./MemberHistoryLinks";
import { t } from "@lingui/core/macro";
import { forgetOfflineMemberData } from "./memberCard/offlineCard";
import { MemberSectionNavigation } from "./MemberSectionNavigation";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { CenteredCardLayout, SettingsLayout } from "../../components/layouts";
import { MemberPortalTabs, useHeldWhileLendingOff } from "./MemberPortalTabs";
import { bootstrapTenant } from "../../lib/api";
import { signOut } from "../auth/signOut";
import { checkSession, sessionUnknownState } from "../auth/sessionCheck";
import { hasClaimSession } from "./MemberClaimSession";
import { MemberAuthPanel } from "./MemberAuthPanel";
import { OrganizationSelfCreation, useOrganizationSelfCreationVisible } from "../organizations/OrganizationSelfCreation";
import { MemberAccountProfile } from "./MemberAccountProfile";
import { MemberAccountSessions } from "./MemberAccountSessions";
import { MemberAccountMembership } from "./MemberAccountMembership";
import { accountKey, ownExports, ownMembership } from "./memberAccountApi";
import { MemberHistory, MemberPrivacy } from "./MemberAccountLifecycle";
import { OwnOrganizations } from "../organizationLeave/OwnOrganizations";
import { MemberAccountExports } from "./MemberAccountExports";
import { MemberAccountDeletion, AccountDeletionReceipt } from "./MemberAccountDeletion";
import type { DeletionResult } from "./accountDeletionApi";
import { SignOutEverywhere } from "../auth/SignOutEverywhere";
import { AccountLinkCard } from "./accountLink/AccountLinkCard";
import { useMergeSuggested } from "./accountLink/accountLinkApi";
import { LanguageSwitcher } from "../../components/shell/LanguageSwitcher";
import { ThemeChoice } from "../../components/ThemeChoice";
import { memberRequest } from "../../lib/api/requests";
import { accountLanguageInit } from "../../lib/accountLanguage";
import { isRetryable } from "../../lib/api/errors";
import { ErrorText } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function MemberAccountPage() {
  const { slug = "" } = useParams();
  const location = useLocation();
  const [search] = useSearchParams();
  const requestedSection = search.get("section") || "profile";
  const [restoring, setRestoring] = useState(true);
  const [signIn, setSignIn] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [left, setLeft] = useState(false);
  const [deleted, setDeleted] = useState<DeletionResult | null>(null);
  const client = useQueryClient();
  useEffect(() => { setLeft(false); }, [slug]);
  useEffect(() => {
    if (!restoring) return;
    let active = true;
    void (async () => {
      await client.cancelQueries({ queryKey: ["member", "account"] });
      client.removeQueries({ queryKey: ["member", "account"] });
      const answer = await checkSession("person");
      if (active) { setSignIn(answer === "out"); setUnknown(answer === "unknown"); setRestoring(false); }
    })();
    return () => { active = false; };
  }, [client, restoring]);
  const authenticated = async () => {
    await client.cancelQueries({ queryKey: ["member"] });
    client.removeQueries({ queryKey: ["member"] });
    setLeft(false);
    setSignIn(false);
  };
  const bootstrap = useQuery({ queryKey: ["member", slug, "bootstrap"], queryFn: () => bootstrapTenant({ slug: slug || undefined }), retry: false });
  const data = bootstrap.data;
  const holding = useHeldWhileLendingOff(data?.makerspace.id, data?.modules, data?.features, !restoring && !signIn && !hasClaimSession());
  const selfService = data?.modules?.includes("membership") && data.modules?.includes("member_accounts") && data.features?.includes("membership.self_service");
  const selfExport = data?.modules?.includes("membership") && data.modules?.includes("member_accounts") && data.features?.includes("membership.self_export");
  // Decision 2125: an export staff prepared for this person is shown even where members cannot request one.
  const accountId = data?.makerspace.id ?? 0;
  const prepared = useQuery({ queryKey: [...accountKey(accountId), "exports", 1], queryFn: () => ownExports(accountId), retry: false,
    enabled: Boolean(!selfExport && !restoring && !signIn && !unknown && !hasClaimSession() && data?.modules?.includes("membership") && data.modules.includes("member_accounts")) });
  const showData = selfExport || Boolean(prepared.data?.count);
  // Decision 2126: stopping renewal and leaving need an own active membership only, never self-service.
  const own = useQuery({ queryKey: [...accountKey(data?.makerspace.id ?? 0), "membership"], queryFn: () => ownMembership(data!.makerspace.id), retry: false,
    enabled: Boolean(!selfService && !restoring && !signIn && !unknown && !hasClaimSession() && data?.modules?.includes("membership")) });
  const membershipTab = selfService || own.isSuccess;
  // Without these answers the page would leave out the Membership or Your data section without a word.
  const missing = [own, prepared].filter(query => query.error && isRetryable(query.error));
  // Until the server has answered, a link to Membership must not open "Delete account" instead.
  const membershipUnknown = !selfService && own.isLoading && ["membership", "profile"].includes(requestedSection);
  const lifecycleOn = (key: string) => Boolean(data?.modules?.includes("membership") && data.features?.includes(`membership.${key}`));
  const historyOn = lifecycleOn("history");
  const privacyOn = lifecycleOn("consent") || lifecycleOn("erasure");
  const home = slug ? `/m/${encodeURIComponent(slug)}/member` : "/member";
  const selfCreationVisible = useOrganizationSelfCreationVisible(!restoring && !signIn && !hasClaimSession());
  const mergeSuggested = useMergeSuggested(!restoring && !signIn && !hasClaimSession());
  if (unknown && !restoring) return <CenteredCardLayout title={t`Your account`} body={null} state={sessionUnknownState(() => setRestoring(true))}
    primary={{ label: t`Member area`, href: home }} />;
  if (signIn && !restoring) return <MemberAuthPanel tenantBrand={data ? { name: data.branding?.display_name || data.makerspace.name, logo: data.branding?.logo_url || data.makerspace.logo_url || undefined } : undefined} makerspaceSlug={slug} onAuthenticated={() => { void authenticated(); }} />;
  const tabs = [["profile", t`Profile`], ["security", t`Security`], ["membership", t`Membership`], ["history", t`Membership history`], ["privacy", t`Privacy`], ["data", t`Your data`], ["deletion", t`Delete account`]].filter(([key]) => ["security", "deletion"].includes(key) || (key === "history" ? historyOn : key === "privacy" ? privacyOn : key === "data" ? showData : key === "membership" ? membershipTab : selfService)).map(([key, label]) => ({ key, label, href: `${location.pathname}?section=${key}` }));
  // Security stays available without replacing the tenant's default account section.
  const defaultSection = selfService ? "profile" : showData ? "data" : membershipTab ? "membership" : "deletion";
  const section = tabs.some(tab => tab.key === requestedSection) ? requestedSection : defaultSection;
  // Organization self-creation is account-wide, so it rides on the default section rather than a gated tab.
  const showSelfCreation = selfCreationVisible && section === defaultSection;
  if (deleted) return <CenteredCardLayout state={{ status: "ready" }} title={t`Your account`} body={t`Deletion request received.`} content={<AccountDeletionReceipt result={deleted} />} primary={{ label: t`Return home`, href: "/" }} />;
  return <MemberPortalTabs modules={data?.modules ?? []} features={data?.features} active="account" space={data ? { id: data.makerspace.id, slug } : undefined} user={{ name: t`Your account`, menu: [{ label: t`Member area`, href: home }], onSignOut: () => { void signOut("person", { clear: () => { forgetOfflineMemberData(); client.clear(); }, done: () => setSignIn(true) }); } }}
    workspace={data ? { name: data.makerspace.name || "Space Works", subtitle: t`Your account`, avatar: data.branding?.logo_url || data.makerspace.logo_url ? { kind: "image", src: data.branding?.logo_url || data.makerspace.logo_url || "" } : { kind: "avatar", name: data.makerspace.name || "Space Works", seed: slug }, locked: true } : undefined}>
    <MemberSectionNavigation>{!restoring && !hasClaimSession() && data ? <MemberHistoryLinks slug={slug} modules={data.modules} features={data.features} holding={holding} /> : null}<nav aria-label={t`Personal account tools`} className="mb-5 flex flex-wrap gap-3"><Link className="desk-button" to={`${home}/account/saved-details`}>{t`Saved details`}</Link><Link className="desk-button" to={`${home}/account/security-activity`}>{t`Security activity`}</Link><Link className="desk-button" to="/account/api-access">{t`API access & connected apps`}</Link><Link className="desk-button" to={`${home}/event-payouts`}>{t`Event reimbursements`}</Link>{data?.features?.includes("events.prize_claims") ? <Link className="desk-button" to={`${home}/prizes`}>{t`My prizes`}</Link> : null}</nav><SettingsLayout header={{ title: t`Account`, subtitle: t`Your personal profile and sign-in security.`, secondary: { label: t`Profile & card →`, href: `${home}/account-portal` } }}
      state={restoring || membershipUnknown || (bootstrap.isLoading && !["security", "deletion"].includes(section)) ? { status: "loading" } : bootstrap.error && !["security", "deletion"].includes(section) ? { status: "error", error: isRetryable(bootstrap.error) ? (t`Couldn't load your account. Try again.`) : (bootstrap.error instanceof Error ? bootstrap.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(bootstrap.error) ? () => void bootstrap.refetch() : undefined } : { status: "ready" }}
      tabs={tabs} activeTab={section} sections={[{ id: section, title: tabs.find(tab => tab.key === section)?.label || t`Account access`, rows: <>
        {left ? <LiveStatus>{t`You have left this makerspace. Your account remains available.`}</LiveStatus> : null}
        {missing.length ? <ErrorText resource={t`all sections of your account`} onRetry={() => missing.forEach(query => { void query.refetch(); })} /> : null}
        {mergeSuggested && section === defaultSection ? <AccountLinkCard suggested /> : null}
        {!restoring && hasClaimSession() ? <p>{t`Sign in with a full account to manage profile, sessions or exports.`}</p> : null}
        {!restoring && !hasClaimSession() && section === "deletion" ? <MemberAccountDeletion slug={slug} onDeleted={setDeleted} /> : null}
        {!restoring && !hasClaimSession() && section === "security" ? <div className="grid gap-6">
          <Link className="desk-button" to="/mfa">{t`Manage two-step sign-in`}</Link>
          <AccountLinkCard suggested={mergeSuggested} />
          <SignOutEverywhere signInHref={location.pathname} onSignedOut={() => setSignIn(true)} />
          {selfService && data ? <MemberAccountSessions key={`sessions-${data.makerspace.id}`} makerspaceId={data.makerspace.id} onSignedOut={() => setSignIn(true)} /> : null}
        </div> : null}
        {!restoring && data && !hasClaimSession() && !left ? <>
          {!selfService && !showData && !["security", "deletion", "history", "privacy"].includes(section) && !(membershipTab && section === "membership") ? <p>{t`Account self-service is disabled for this makerspace.`}</p> : null}
          {selfService && section === "profile" ? <MemberAccountProfile key={`profile-${data.makerspace.id}`} makerspaceId={data.makerspace.id} /> : null}
          {membershipTab && section === "membership" ? <MemberAccountMembership key={`membership-${data.makerspace.id}`} selfService={Boolean(selfService)} makerspaceId={data.makerspace.id} onLeft={() => setLeft(true)} /> : null}
          {historyOn && section === "history" ? <MemberHistory key={`history-${data.makerspace.id}`} makerspaceId={data.makerspace.id} /> : null}
          {privacyOn && section === "privacy" ? <MemberPrivacy key={`privacy-${data.makerspace.id}`} makerspaceId={data.makerspace.id} consentOn={lifecycleOn("consent")} erasureOn={lifecycleOn("erasure")} /> : null}
          {showData && section === "data" ? <MemberAccountExports key={`exports-${data.makerspace.id}`} makerspaceId={data.makerspace.id} canRequest={Boolean(selfExport)} /> : null}
        </> : null}
      </> }, ...(!restoring && !signIn && !hasClaimSession() && section === (tabs[0]?.key || "profile") ? [{ id: "your-organizations", title: t`Organization memberships`, rows: <OwnOrganizations /> }] : []), ...(showSelfCreation ? [{ id: "create-organization", title: t`Create your organization`, rows: <OrganizationSelfCreation /> }] : []), ...(!restoring && !signIn && !hasClaimSession() && section === defaultSection ? [{ id: "language", title: t`Language`, rows: <LanguageSwitcher variant="select" onPersist={(code) => memberRequest("/auth/me", accountLanguageInit(code))} /> }] : []),
        // Parity A3: Light / Dark / System. A device choice, so it needs no account write.
        ...(!restoring && !signIn && section === defaultSection ? [{ id: "appearance", title: t`Appearance`, rows: <ThemeChoice /> }] : [])]} /></MemberSectionNavigation>
  </MemberPortalTabs>;
}
