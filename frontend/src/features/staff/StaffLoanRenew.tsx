import { t } from "@lingui/core/macro";
import { useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { BoxArt } from "../../components/BoxSpinner";
import { toast } from "../../components/ui/toastStore";
import { renewalRefusalText } from "./lendingRefusals";

export function StaffLoanRenew({ makerspaceId, requestId }: { makerspaceId: number; requestId: number }) {
  const client = useQueryClient();
  const operation = useRef<{ loan: string; key: string } | undefined>(undefined);
  const renew = useMutation({
    mutationFn: () => {
      const loan = `${makerspaceId}/${requestId}`;
      if (operation.current?.loan !== loan) operation.current = { loan, key: crypto.randomUUID() };
      return staffRequest(`/admin/makerspace/${makerspaceId}/loans/${requestId}/renew`, {
        method: "POST", body: JSON.stringify({}), headers: { "Idempotency-Key": operation.current.key },
      });
    },
    onSuccess: async () => {
      operation.current = undefined;
      toast(t`Loan renewed.`);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["active", makerspaceId] }),
        client.invalidateQueries({ queryKey: ["direct-loans", makerspaceId] }),
        client.invalidateQueries({ queryKey: ["request-timeline", requestId] }),
        client.invalidateQueries({ queryKey: ["ledger", makerspaceId] }),
        client.invalidateQueries({ queryKey: ["ledger", "all"] }),
        client.invalidateQueries({ queryKey: ["dashboard", makerspaceId] }),
      ]);
    },
  });
  return <span>
    <button className="desk-button" type="button" disabled={renew.isPending} onClick={() => renew.mutate()}>
      {renew.isPending ? <><BoxArt size={16} mono />{t`Renewing…`}</> : t`Renew loan`}
    </button>
    {renew.error ? <span className="block text-xs text-danger" role="alert">{renewalRefusalText(renew.error)}</span> : null}
  </span>;
}
