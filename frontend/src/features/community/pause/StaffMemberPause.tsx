import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { useOptionalTenant } from "../../../lib/tenant";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { guestErrorText } from "../../guestPasses/api";
import { pauseKeys, pauseStaffApi, type MembershipPause, type PauseInput } from "./api";
import { PauseForm } from "./PauseForm";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** The reason sits inside the sentence, never glued on after it (line-web-02-r2 F7, P1-F12). */
function pausedText({ resume_at, reason }: MembershipPause) {
  const until = formatDate(resume_at);
  return reason ? t`Paused until ${until}: ${reason}. No charges are raised, and the member can't borrow, book, use machines or check in.`
    : t`Paused until ${until}. No charges are raised, and the member can't borrow, book, use machines or check in.`;
}

/**
 * Pause or resume one member from their terms dialog (decision 980). Shown only while `membership.freeze` is on; the
 * server enforces manage_members and the same switch. Pausing refreshes the roster, terms and payments views because
 * a resume moves term dates and a pause stops charges.
 */
export function StaffMemberPause({ makerspaceId, membershipId, features }: { makerspaceId: number; membershipId: number; features: readonly string[] }) {
  const on = features.includes("membership.freeze");
  const bootstrap = useOptionalTenant()?.bootstrap;
  const timeZone = bootstrap?.makerspace.id === makerspaceId ? bootstrap.makerspace.timezone : undefined;
  const client = useQueryClient();
  const list = useQuery({ queryKey: pauseKeys.activeFor(makerspaceId, membershipId), queryFn: () => pauseStaffApi.activeFor(makerspaceId, membershipId), enabled: on });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: pauseKeys.staff(makerspaceId).slice(0, 3) });
    void client.invalidateQueries({ queryKey: ["members", makerspaceId] });
    void client.invalidateQueries({ queryKey: ["payments", makerspaceId] });
  };
  const start = useMutation({ mutationFn: (input: PauseInput) => pauseStaffApi.start(makerspaceId, membershipId, input), onSuccess: refresh });
  const resume = useMutation({ mutationFn: () => pauseStaffApi.resume(makerspaceId, membershipId), onSuccess: refresh });
  if (!on || list.isLoading) return null;
  if (list.isError) return <QueryErrors queries={[list]} />;
  const active = list.data?.results.find((row) => row.membership === membershipId && row.status === "active");
  return <section aria-label={t`Membership pause`} className="mt-4 grid gap-3 rounded-2xl border border-line bg-panel p-4">
    <h3 className="title-section">{t`Membership pause`}</h3>
    {active ? <>
      <LiveStatus className="text-sm text-ink">{pausedText(active)}</LiveStatus>
      <div><button type="button" className="desk-button min-h-11" disabled={resume.isPending} onClick={() => resume.mutate()}>{resume.isPending ? t`Resuming…` : t`Resume now`}</button></div>
      {resume.error ? <ErrorText message={guestErrorText(resume.error)}
        onRetry={isRetryable(resume.error) ? () => resume.mutate() : undefined} /> : null}
    </> : <>
      <PauseForm timeZone={timeZone} busy={start.isPending} error={start.error} onRetry={start.variables ? () => start.mutate(start.variables!) : undefined} submitLabel={t`Pause membership`} onSubmit={(input) => { if (!start.isPending) start.mutate(input); }} />
    </>}
  </section>;
}
