import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { DetailLayout } from "../../components/layouts";
import { Callout, KeyValueCard, StatusPill } from "../../components/ui";
import { RouteLink } from "../../components/ui/RouteLink";
import { StructuredApiError } from "../../lib/api";
import { MemberJobsShell, type MemberJobsContext } from "../machine-jobs/MemberJobsShell";
import {
  fetchSessionPreview, refusalText, sessionErrorMessage, sessionKeys, startSession, stopSession, type SessionPreview,
} from "./api";
import { MachineTypeGuide } from "../machine-guide/MachineTypeGuide";
import { EventPurposePicker } from "../machine-event-use/EventPurposePicker";
import { SessionTimerCard } from "./SessionTimerCard";
import { duration, rateLine } from "./sessionFormat";
import { formatZonedDateTime } from "../../lib/format";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { ReportProblem } from "../repairs/ReportProblem";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { WokuPose } from "../../components/delight/WokuPose";

/** Refusals that mean a role, an induction or access is missing: Woku's "no-access" moment,
 * except on a card that shows a price (Woku stays off money screens). */
const NEEDS_ACCESS = ["membership_required", "no_machine_access", "machine_access_expired", "machine_quiz_required"];

/** The "Use this machine" sheet: what a session costs and its rules, then Start. */
function StartSheet({ memberHref, preview, onStart, starting, error, makerspaceId, eventId, onEvent, timeZone }: {
  memberHref: string; preview: SessionPreview; onStart: () => void; starting: boolean; error?: string; timeZone?: string;
  makerspaceId?: number; eventId: string; onEvent: (eventId: string) => void;
}) {
  return <section className="desk-panel grid gap-4 p-5" aria-labelledby="use-machine-title">
    <div><h2 id="use-machine-title" className="title-panel">{t`Use this machine`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Start when you begin and tap Stop when you finish. Your time is recorded from Start to Stop.`}</p></div>
    <dl className="grid gap-2 text-sm">
      <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Rate`}</dt>
        <dd>{preview.billing && preview.rate ? rateLine(preview.rate) : t`Free to use`}</dd></div>
      {preview.rate?.discount_name ? <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Your discount`}</dt>
        <dd>{preview.rate.discount_name}</dd></div> : null}
      <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Longest session`}</dt><dd>{duration(preview.max_minutes)}</dd></div>
      {preview.closes_at ? <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Space closes`}</dt>
        <dd>{formatZonedDateTime(preview.closes_at, timeZone)}</dd></div> : null}
    </dl>
    <p className="text-sm text-muted">{t`A session you forget to stop ends by itself at the longest length, when you check out or at closing time.`}{preview.billing ? t` The price shown is the price used; staff confirm any charge.` : ""}</p>
    <EventPurposePicker makerspaceId={makerspaceId} value={eventId} onChange={onEvent} disabled={starting} />
    {!preview.can_start && !(preview.billing && preview.rate) && NEEDS_ACCESS.includes(preview.refusal?.code ?? "") ? <WokuPose pose="no-access" size={96} /> : null}
    {preview.can_start ? null : <LiveStatus as="div"><Callout size="inline" tone="warn" lead={refusalText(preview.refusal)} /></LiveStatus>}
    {preview.refusal?.code === "machine_quiz_required" && preview.refusal.quiz_id ? <RouteLink className="desk-button min-h-11 justify-self-start" href={`${memberHref}?test=${preview.refusal.quiz_id}#tests`}>{t`Take the test`}</RouteLink> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    <button type="button" className="desk-button-brand min-h-12 justify-self-stretch sm:justify-self-start"
      disabled={!preview.can_start || starting} onClick={onStart}>{starting ? <><BoxArt size={16} mono />{t`Starting…`}</> : t`Start session`}</button>
  </section>;
}

function UseMachine({ machineId, context }: { machineId: number; context: MemberJobsContext }) {
  const client = useQueryClient();
  const preview = useQuery({ queryKey: sessionKeys.preview(machineId), queryFn: () => fetchSessionPreview(machineId),
    enabled: context.ready && machineId > 0, retry: false,
    refetchInterval: current => current.state.data?.live_session ? 60_000 : false });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: sessionKeys.preview(machineId) });
    void client.invalidateQueries({ queryKey: sessionKeys.allMine });
  };
  // A refusal means this page is out of date: the session closed elsewhere, someone else started, the price moved.
  const refreshIfRefused = (error: unknown) => { if (error instanceof StructuredApiError && error.status >= 400 && error.status < 500) refresh(); };
  const [eventId, setEventId] = useState("");
  // "always": offline, a session must fail now, not open by itself when the connection returns (screens-02b-r6 F1).
  const start = useMutation({ networkMode: "always", mutationFn: (digest: string) => startSession(machineId, digest, ...(eventId ? [Number(eventId)] as const : [])), onSuccess: refresh,
    onError: refreshIfRefused });
  const stop = useMutation({ mutationFn: (id: number) => stopSession(id), onSuccess: refresh, onError: refreshIfRefused });
  const data = preview.data;
  const missing = preview.error instanceof StructuredApiError && [403, 404].includes(preview.error.status);
  const live = data?.live_session ?? null;
  const history = context.path("member/machine-sessions");
  return <DetailLayout back={{ label: t`My machine sessions`, href: history }}
    state={context.bootstrapError ? { status: "error", error: isRetryable(context.bootstrapFailure) ? t`Couldn't load this makerspace. Try again.` : context.bootstrapFailure?.message, onRetry: context.onRetryBootstrap }
      : !context.ready || (preview.isPending && machineId > 0) ? { status: "loading" }
      : preview.isError && !missing ? { status: "error", error: isRetryable(preview.error) ? (t`Couldn't load this machine. Try again.`) : (preview.error instanceof Error ? preview.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(preview.error) ? () => { void preview.refetch(); } : undefined }
      : { status: "ready" }}
    isEmpty={missing || machineId <= 0}
    empty={{ mascot: <WokuPose pose="no-access" />, message: t`This machine isn't available for sessions here. Ask staff if you think it should be.`, action: { label: t`My machine sessions`, href: history } }}
    title={data?.machine_name ?? t`Machine`} identity={{ kind: "icon", icon: "Cog", tone: "accent" }}
    status={data ? <StatusPill tone={live ? "info" : data.can_start ? "success" : "warn"} label={live ? t`In use by you` : data.can_start ? t`Ready` : t`Not available now`} /> : undefined}
    meta={data ? [data.machine_type_name] : undefined}
    main={data ? <div className="grid gap-5">
      {live ? null : <MachineTypeGuide makerspaceId={context.makerspaceId} typeId={data.machine_type_id} when="session_start" />}
      {live ? <SessionTimerCard session={live} maxMinutes={data.max_minutes} onStop={() => stop.mutate(live.id)} stopping={stop.isPending}
        error={stop.isError ? sessionErrorMessage(stop.error) : undefined} />
        : <StartSheet memberHref={context.path("member")} preview={data} onStart={() => start.mutate(data.digest)} starting={start.isPending}
          makerspaceId={context.makerspaceId} eventId={eventId} onEvent={setEventId} timeZone={context.timeZone}
          error={start.isError ? sessionErrorMessage(start.error) : undefined} />}
      {stop.isError && !live ? <p role="alert" className="text-sm text-danger">{sessionErrorMessage(stop.error)}</p> : null}
      {stop.isSuccess && !live ? <LiveStatus className="text-sm">{t`Session stopped after ${ph({ duration: duration(stop.data.minutes) })}.`}{stop.data.charge_state === "raised" ? t` Its charge is in your payments.` : ""}</LiveStatus> : null}
      {/* Decision 2139 (persona-fx-machines F12): any active member reports this machine broken, used or not. */}
      {(context.features ?? []).includes("machines.issue_reporting") ? <div className="justify-self-start">
        <ReportProblem source={{ makerspace_slug: context.slug, machine_id: machineId }} label={t({ id: "machines.use.reportBroken", message: "Report this machine broken" })} /></div> : null}
      {/* Decision 223 (d) / 2140: a qualified instructor (the server's `may_instruct`) leads a workshop here. */}
      {(context.features ?? []).includes("machines.supervised_sessions") && data.may_instruct ? <RouteLink className="desk-button justify-self-start"
        href={context.path(`machines/${machineId}/supervise`)}>{t`Lead a supervised session`}</RouteLink> : null}
    </div> : null}
    aside={data ? <KeyValueCard items={[{ label: t`Machine`, value: data.machine_name }, { label: t`Type`, value: data.machine_type_name }]} /> : undefined} />;
}

/** `machines/:machineId/use`: where the machine's QR lands. */
export function UseMachinePage() {
  const { machineId = "" } = useParams();
  const id = /^\d+$/.test(machineId) ? Number(machineId) : 0;
  return <MemberJobsShell>{context => <UseMachine machineId={id} context={context} />}</MemberJobsShell>;
}
