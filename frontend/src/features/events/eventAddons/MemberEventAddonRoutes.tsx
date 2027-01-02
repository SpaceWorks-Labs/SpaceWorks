import { LogoLoader } from "../../../components/LogoLoader";
import { LayoutFrame } from "../../../components/layouts/LayoutFrame";
import { ErrorBlock } from "../../../components/ui";
import { t } from "@lingui/core/macro";
import { Route, Routes, useNavigate, useParams } from "react-router-dom";
import { useTenant } from "../../../lib/tenant";
import { useTenantBootstrap } from "../../inventory/usePublicInventory";
import { ProgrammeAccess } from "../programme/ProgrammeAccess";
import { Reimbursements, ReimbursementRequest, ReimbursementClaim, ReimbursementAppeal } from "../reimbursements";
import { PageHelp } from "../../help/PageHelp";
import { StageForms, StageForm } from "../stagedForms";
import { LinkedStageForm } from "../stagedForms/StageForms";
import { MemberPayoutHistory, MemberPayoutDetail } from "../../finance/eventPayouts";
import { MyPrizes } from "../prizes";
import { eventAddonPaths, eventPayoutPaths, memberEventAddonHref, prizePaths } from "./routeNames";

/** The makerspace comes from the tenant context, never from an unchecked URL label. */
function useMakerspace() {
  const tenant = useTenant();
  const { slug } = useParams();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const bootstrap = useTenantBootstrap(makerspaceSlug, tenant.mode === "central" && Boolean(makerspaceSlug));
  const makerspaceId = tenant.mode === "single" ? tenant.makerspaceId : bootstrap.data?.makerspace.id ?? null;
  const modules = (tenant.mode === "single" ? tenant.bootstrap : bootstrap.data)?.modules;
  return { slug: makerspaceSlug, makerspaceId, modules, loading: tenant.loading || bootstrap.isLoading,
    error: bootstrap.data ? null : bootstrap.error, refetch: () => { void bootstrap.refetch(); } };
}

/** line-web-03-r3 F7: a failed central bootstrap is the page's error, with Retry, not "unavailable here". */
function SpaceFailed({ space }: { space: ReturnType<typeof useMakerspace> }) {
  return <LayoutFrame standalone width="narrow"><ErrorBlock error={space.error} onRetry={space.refetch} /></LayoutFrame>;
}

type AddonKind = "reimbursement" | "stages" | "response";

function positiveId(value: string | undefined): number | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : null;
}

function EventAddonPage({ kind }: { kind: AddonKind }) {
  const params = useParams();
  const navigate = useNavigate();
  const space = useMakerspace();
  const eventId = positiveId(params.eventId);
  const responseId = positiveId(params.responseId);
  const stageFormId = positiveId(params.stageFormId);
  if (space.loading) return <LogoLoader label={t`Loading…`} />;
  if (space.error) return <SpaceFailed space={space} />;
  const reimbursementOff = kind === "reimbursement" && !space.modules?.includes("event_reimbursements");
  if (!space.makerspaceId || !eventId || (kind === "response" && !responseId) || (params.stageFormId && !stageFormId) || reimbursementOff) return <LayoutFrame standalone width="narrow"><p role="alert">{t`This event page is unavailable here.`}</p></LayoutFrame>;
  const makerspaceId = space.makerspaceId;
  const go = (suffix: string) => navigate(memberEventAddonHref(space.slug, eventId, suffix));
  const backHref = memberEventAddonHref(space.slug, eventId, "reimbursement");
  const payouts = `${space.slug ? `/m/${encodeURIComponent(space.slug)}` : ""}/member/event-payouts`;
  return <ProgrammeAccess slug={space.slug}>{user => {
    const scope = { actorId: user.id, makerspaceId, eventId };
    if (kind === "response" && responseId) return <StageForm scope={scope} responseId={responseId} />;
    if (kind === "stages" && stageFormId) return <LinkedStageForm scope={scope}
      stageFormId={stageFormId} backHref={memberEventAddonHref(space.slug, eventId, "stage-forms")} />;
    if (kind === "stages") return <StageForms scope={scope} onOpen={responseId => go(`stage-responses/${responseId}`)} />;
    if (params.view === "request") return <ReimbursementRequest scope={scope} backHref={backHref} />;
    if (params.view === "claim") return <ReimbursementClaim scope={scope} backHref={backHref} />;
    if (params.view === "appeal") return <ReimbursementAppeal scope={scope} backHref={backHref} />;
    return <><PageHelp article="member/travel-support" topic={t`travel support`} slug={space.slug} />
      <Reimbursements scope={scope} onRequest={() => go("reimbursement/request")} onClaim={() => go("reimbursement/claim")}
        onAppeal={() => go("reimbursement/appeal")} onPayout={id => navigate(`${payouts}/${id}`)} /></>;
  }}</ProgrammeAccess>;
}

/** Owner payout history works on any live host, without Events, the add-on or a membership. */
function EventPayoutPage() {
  const params = useParams();
  const navigate = useNavigate();
  const space = useMakerspace();
  const base = `${space.slug ? `/m/${encodeURIComponent(space.slug)}` : ""}/member/event-payouts`;
  return <ProgrammeAccess slug={space.slug}>{user => params.obligationId
    ? <MemberPayoutDetail actorId={user.id} id={params.obligationId} backHref={base} />
    : <MemberPayoutHistory actorId={user.id} onOpen={id => navigate(`${base}/${id}`)} />}</ProgrammeAccess>;
}

/** "My prizes" (hack-money G3/G4/G6): this space's prizes for the signed-in member. */
function PrizesPage() {
  const space = useMakerspace();
  if (space.loading) return <LogoLoader label={t`Loading…`} />;
  if (space.error) return <SpaceFailed space={space} />;
  const makerspaceId = space.makerspaceId;
  if (!makerspaceId) return <LayoutFrame standalone width="narrow"><p role="alert">{t`Prizes are unavailable here.`}</p></LayoutFrame>;
  return <ProgrammeAccess slug={space.slug}>{user => <MyPrizes scope={{ makerspaceId, actorId: user.id }} />}</ProgrammeAccess>;
}

function addonKind(path: string): AddonKind {
  return path.includes("stage-responses") ? "response" : path.includes("stage-forms") ? "stages" : "reimbursement";
}

export function MemberEventAddonRoutes() {
  return <Routes>
    {eventAddonPaths.map(path => <Route key={path} path={path} element={<EventAddonPage kind={addonKind(path)} />} />)}
    {eventPayoutPaths.map(path => <Route key={path} path={path} element={<EventPayoutPage />} />)}
    {prizePaths.map(path => <Route key={path} path={path} element={<PrizesPage />} />)}
  </Routes>;
}
