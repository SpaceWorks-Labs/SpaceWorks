import { t } from "@lingui/core/macro";
import { useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { memberRequest } from "../../lib/api";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { ErrorText } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { BoxArt } from "../../components/BoxSpinner";

export function MemberLoanRenew({ makerspaceId, makerspaceSlug, requestId }: {
  makerspaceId: number; makerspaceSlug: string; requestId: number;
}) {
  const client = useQueryClient();
  const operation = useRef<string | undefined>(undefined);
  const renew = useMutation({
    mutationFn: () => {
      operation.current ??= crypto.randomUUID();
      return memberRequest<{ return_due_at: string; renewal_count: number }>(
        `/member/makerspaces/${makerspaceId}/loans/${requestId}/renew`,
        { method: "POST", body: JSON.stringify({}), headers: { "Idempotency-Key": operation.current } },
      );
    },
    // The membership dashboard and the account-only borrowing page both list the loan.
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] }),
      client.invalidateQueries({ queryKey: ["member", "borrowing-history"] }),
    ]),
  });
  return <div className="mt-1">
    <button type="button" className="desk-button" disabled={renew.isPending || renew.isSuccess} onClick={() => renew.mutate()}>
      {renew.isPending ? <><BoxArt size={16} mono />{t`Renewing...`}</> : renew.isSuccess ? t`Loan renewed` : t`Renew loan`}
    </button>
    {renew.error ? <ErrorText message={eligibilityMessage(renew.error) ?? renew.error.message}
      onRetry={isRetryable(renew.error) ? () => renew.mutate() : undefined} /> : null}
  </div>;
}
