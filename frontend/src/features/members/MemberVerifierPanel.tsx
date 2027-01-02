import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, ErrorText, Field, Pagination } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { memberRequest } from "../../lib/api";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";

type PendingMember = { membership_id: number; display_name: string; username: string };
type PendingPage = { results: PendingMember[]; next: string | null };

export function MemberVerifierPanel({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [membershipId, setMembershipId] = useState("");
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [page, setPage] = useState(1);
  const pending = useQuery({
    queryKey: ["member", "pending-verifications", makerspaceId, page],
    queryFn: () => memberRequest<PendingPage>(`/member/makerspaces/${makerspaceId}/verification?page=${page}`),
    retry: false,
  });
  useStepBackPage(pending, page, setPage);
  // line-web-04b-r5: the ID is read as a whole number of 1 or more; "1.5" or "0" is named at the box and sends nothing.
  const typedId = parseIntegerDraft(membershipId, 1);
  const verify = useMutation({
    mutationFn: (verified: boolean) => {
      if (typedId.value === null) throw new Error(typedId.error ?? "");
      return memberRequest<{ display_name: string }>(`/member/makerspaces/${makerspaceId}/verification`, { method: "POST", body: JSON.stringify({ membership_id: typedId.value, verified }) });
    },
    onSuccess: () => {
      setPage(1);
      void client.invalidateQueries({ queryKey: ["member"] });
    },
  });
  const valid = typedId.value !== null;
  const errors = placeFieldErrors(verify.error, ["membership_id"]);
  const submit = (verified: boolean) => { if (valid && !verify.isPending) verify.mutate(verified); };
  return <section className="desk-panel p-5"><h2 className="title-panel">{t`Member verification`}</h2>
    {pending.isPending ? <LiveStatus className="mt-2 text-sm text-muted">{t`Loading members awaiting verification…`}</LiveStatus> : null}
    {pending.isError ? <ErrorText announcement="status" message={t`Couldn't load members awaiting verification.`}
      onRetry={isRetryable(pending.error) ? () => { void pending.refetch(); } : undefined} /> : null}
    {!pending.error && pending.data?.results?.length === 0 ? <p className="mt-2 text-sm text-muted">{t`No members are awaiting verification.`}</p> : null}
    {!pending.error && pending.data?.results?.length ? <ul className="my-3 divide-y divide-border">
      {pending.data.results.map((member) => <li key={member.membership_id} className="py-1">
        <button className="desk-button" type="button" aria-pressed={membershipId === String(member.membership_id)}
          disabled={verify.isPending} onClick={() => { setMembershipId(String(member.membership_id)); verify.reset(); }}>
          {member.display_name}{member.display_name !== member.username ? ` (@${member.username})` : null}
        </button>
      </li>)}
    </ul> : null}
    {page > 1 || pending.data?.next ? <Pagination page={page} hasNext={Boolean(pending.data?.next)}
      disabled={pending.isFetching} onChange={setPage} /> : null}
    <Field label={t`Membership ID`} error={(membershipId.trim() ? typedId.error : null) ?? errors.on("membership_id")}><input className="desk-input" inputMode="numeric" value={membershipId} onChange={(event) => { setMembershipId(event.target.value); verify.reset(); }} disabled={verify.isPending} /></Field>
    <div className="mt-3 flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none"><button className="desk-button-primary" disabled={!valid || verify.isPending} onClick={() => submit(true)}>{t`Verify member`}</button>
      <button className="desk-button" disabled={!valid || verify.isPending} onClick={() => setConfirmRemove(true)}>{t`Remove verification…`}</button></div>
    {verify.isPending ? <LiveStatus className="text-sm text-muted">{t`Updating verification…`}</LiveStatus> : null}
    {verify.isSuccess ? <LiveStatus className="text-sm text-success-ink">{verify.variables ? t`Verification recorded for ${ph({ displayName: verify.data.display_name })}.` : t`Verification removed for ${ph({ displayName: verify.data.display_name })}.`}</LiveStatus> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={isRetryable(verify.error) && verify.variables !== undefined ? () => submit(verify.variables!) : undefined} /> : null}
    {/* UX-PRO M3: removing someone else's verification asks first. */}
    <ConfirmDialog open={confirmRemove} tone="danger" title={t`Remove verification for membership #${membershipId}?`}
      message={t`That member is no longer shown as verified until someone verifies them again.`} confirmLabel={t`Remove verification`}
      pending={verify.isPending} onCancel={() => setConfirmRemove(false)} onConfirm={() => verify.mutate(false, { onSettled: () => setConfirmRemove(false) })} />
  </section>;
}
