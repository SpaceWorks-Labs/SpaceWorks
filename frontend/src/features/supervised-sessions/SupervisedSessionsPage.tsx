import { t } from "@lingui/core/macro";
import { isRetryable } from "../../lib/api/errors";
import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";

import { DetailLayout } from "../../components/layouts";
import { ErrorText } from "../../components/ui";
import { MemberJobsShell, type MemberJobsContext } from "../machine-jobs/MemberJobsShell";
import { fetchSessionPreview, sessionKeys } from "../machine-sessions/api";
import { SupervisedWorkspace } from "./SupervisedWorkspace";

const FEATURE = "machines.supervised_sessions";

function Supervised({ context, machineId, sessionId }: { context: MemberJobsContext; machineId?: number; sessionId: number | null }) {
  const on = (context.features ?? []).includes(FEATURE);
  // The machine's own name, from the preview its "Use this machine" page shows; without one, plain words.
  const machine = useQuery({ queryKey: sessionKeys.preview(machineId ?? 0), queryFn: () => fetchSessionPreview(machineId ?? 0),
    enabled: on && context.ready && Boolean(machineId), retry: false });
  const machineName = machine.data?.machine_name;
  return <>{machine.error && isRetryable(machine.error) ? <ErrorText resource={t`the name of this machine`} onRetry={() => void machine.refetch()} /> : null}<DetailLayout title={!machineId ? t`Supervised sessions` : machineName ? t`Supervise ${machineName}` : t`Supervise this machine`}
    back={{ label: t`Member area`, href: context.path("member") }} identity={{ kind: "icon", icon: "HardHat", tone: "accent" }}
    meta={[t`Lead a workshop: add the people you supervise and record each use of the machine.`]}
    state={context.bootstrapError ? { status: "error", error: isRetryable(context.bootstrapFailure) ? t`Couldn't load this makerspace. Try again.` : context.bootstrapFailure?.message, onRetry: context.onRetryBootstrap }
      : !context.ready ? { status: "loading" } : { status: "ready" }}
    isEmpty={!on || context.makerspaceId == null}
    empty={{ message: t`Supervised sessions aren't offered here. Ask staff if you think they should be.`, action: { label: t`Member area`, href: context.path("member") } }}
    main={on && context.makerspaceId != null
      ? <SupervisedWorkspace makerspaceId={context.makerspaceId} machineId={machineId} initialSessionId={sessionId} /> : null} /></>;
}

/** `member/supervised-sessions` (the instructor's sessions, `?session=` opens one) and
 *  `machines/:machineId/supervise` (start one on that machine). Member routes; staff use the drawer. */
export function SupervisedSessionsPage() {
  const { machineId = "" } = useParams();
  const [params] = useSearchParams();
  const machine = /^\d+$/.test(machineId) ? Number(machineId) : undefined;
  const session = Number(params.get("session")) || null;
  return <MemberJobsShell>{context => <Supervised context={context} machineId={machine} sessionId={session} />}</MemberJobsShell>;
}
