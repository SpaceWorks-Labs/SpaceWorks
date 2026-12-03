import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { memberRequest } from "../../lib/api";

export function MemberVerifierPanel({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [membershipId, setMembershipId] = useState("");
  const [confirmRemove, setConfirmRemove] = useState(false);
  const verify = useMutation({
    mutationFn: (verified: boolean) => memberRequest<{ display_name: string }>(`/member/makerspaces/${makerspaceId}/verification`, { method: "POST", body: JSON.stringify({ membership_id: Number(membershipId), verified }) }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["member"] }); },
  });
  const valid = /^[1-9]\d*$/.test(membershipId);
  const errors = placeFieldErrors(verify.error, ["membership_id"]);
  const submit = (verified: boolean) => { if (valid && !verify.isPending) verify.mutate(verified); };
  return <section className="desk-panel p-5"><h2 className="title-panel">{t`Member verification`}</h2>
    <p className="mt-2 text-sm text-muted">{t`Enter the membership ID supplied by staff. You can verify members in your makerspace; you cannot verify yourself.`}</p>
    <Field label={t`Membership ID`} error={errors.on("membership_id")}><input className="desk-input" inputMode="numeric" value={membershipId} onChange={(event) => { setMembershipId(event.target.value); verify.reset(); }} disabled={verify.isPending} /></Field>
    <div className="mt-3 flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none"><button className="desk-button-primary" disabled={!valid || verify.isPending} onClick={() => submit(true)}>{t`Verify member`}</button>
      <button className="desk-button" disabled={!valid || verify.isPending} onClick={() => setConfirmRemove(true)}>{t`Remove verification…`}</button></div>
    {verify.isPending ? <p role="status" className="text-sm text-muted">{t`Updating verification…`}</p> : null}
    {verify.isSuccess ? <p role="status" className="text-sm text-success-ink">{verify.variables ? t`Verification recorded for ${verify.data.display_name}.` : t`Verification removed for ${verify.data.display_name}.`}</p> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={isRetryable(verify.error) && verify.variables !== undefined ? () => submit(verify.variables!) : undefined} /> : null}
    {/* UX-PRO M3: removing someone else's verification asks first. */}
    <ConfirmDialog open={confirmRemove} tone="danger" title={t`Remove verification for membership #${membershipId}?`}
      message={t`That member is no longer shown as verified until someone verifies them again.`} confirmLabel={t`Remove verification`}
      pending={verify.isPending} onCancel={() => setConfirmRemove(false)} onConfirm={() => verify.mutate(false, { onSettled: () => setConfirmRemove(false) })} />
  </section>;
}
