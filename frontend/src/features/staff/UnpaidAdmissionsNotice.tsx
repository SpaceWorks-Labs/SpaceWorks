import { ph, t } from "@lingui/core/macro";
import { plural } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { updatePlan, type MembershipPlan } from "./membershipPlansApi";

/** Decision 2298: a closed plan keeps its promises. Staff are told who has not paid and may cancel. */
export function UnpaidAdmissionsNotice({ plan, onChanged }: { plan: MembershipPlan; onChanged: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const cancel = useMutation({ mutationFn: () => updatePlan(plan.id, { cancel_unpaid_admissions: true }), onSuccess: onChanged });
  const count = plan.unpaid_admissions ?? 0;
  if (!count) return null;
  return <div className="mt-2 text-sm text-ink">
    <p>{t`${ph({ planName: plan.name })} is closed to new members.`} {plural(count, { one: "# approved person has not paid yet.", other: "# approved people have not paid yet." })} {t`They can still pay and join for 14 days after the charge was raised, or until its due date if that is later.`}</p>
    <button type="button" className="desk-button-danger mt-2" disabled={cancel.isPending} onClick={() => setConfirming(true)}>{t`Cancel unpaid charges`}</button>
    <ConfirmDialog open={confirming} title={t`Cancel the unpaid charges?`} tone="danger"
      message={t`Each application is closed with its charge, and each person is told why and what they can do.`}
      confirmLabel={t`Cancel charges`} cancelLabel={t`Keep them`}
      onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); cancel.mutate(); }} />
    <ErrorBlock className="mt-2" error={cancel.error} onRetry={() => cancel.mutate()} />
  </div>;
}
