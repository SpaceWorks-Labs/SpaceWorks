import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { useOptionalTenant } from "../../../lib/tenant";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { guestErrorText } from "../../guestPasses/api";
import { pauseKeys, pauseMemberApi, type PauseInput } from "./api";
import { PauseForm } from "./PauseForm";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/**
 * The member's own pause (decision 980): while paused, when it ends and a way to resume early; otherwise a form when the
 * space lets members pause themselves. Renders nothing when the feature is off (404) or there is nothing to do.
 */
export function MemberPausePanel({ makerspaceId }: { makerspaceId: number }) {
  const bootstrap = useOptionalTenant()?.bootstrap;
  const timeZone = bootstrap?.makerspace.id === makerspaceId ? bootstrap.makerspace.timezone : undefined;
  const client = useQueryClient();
  const state = useQuery({ queryKey: pauseKeys.mine(makerspaceId), queryFn: () => pauseMemberApi.mine(makerspaceId), retry: false });
  const refresh = () => client.invalidateQueries({ queryKey: pauseKeys.mine(makerspaceId) });
  const start = useMutation({ mutationFn: (input: PauseInput) => pauseMemberApi.start(makerspaceId, input), onSuccess: refresh });
  const resume = useMutation({ mutationFn: () => pauseMemberApi.resume(makerspaceId), onSuccess: refresh });
  if (state.error && isRetryable(state.error)) return <QueryErrors queries={[state]} />;
  if (state.isError || !state.data) return null;
  const { pause, can_start: canStart } = state.data;
  if (!pause && !canStart) return null;
  return <section aria-labelledby="my-pause-title" className="desk-panel grid gap-3 p-5">
    <h2 id="my-pause-title" className="title-panel">{t`Membership pause`}</h2>
    {pause ? <>
      <LiveStatus className="text-sm text-ink">{t`Your membership is paused until ${ph({ date: formatDate(pause.resume_at) })}. Nothing is charged and borrowing is suspended; your term moves later by the time you were away.`}</LiveStatus>
      <div><button type="button" className="desk-button-brand min-h-11" disabled={resume.isPending} onClick={() => resume.mutate()}>{resume.isPending ? t`Resuming…` : t`Resume now`}</button></div>
      {resume.error ? <ErrorText message={guestErrorText(resume.error)}
        onRetry={isRetryable(resume.error) ? () => resume.mutate() : undefined} /> : null}
    </> : <>
      <p className="text-sm text-muted">{t`Going away? Pause your membership and pick the day it starts again.`}</p>
      <PauseForm timeZone={timeZone} busy={start.isPending} error={start.error} onRetry={start.variables ? () => start.mutate(start.variables!) : undefined} submitLabel={t`Pause my membership`} onSubmit={(input) => { if (!start.isPending) start.mutate(input); }} />
    </>}
  </section>;
}
