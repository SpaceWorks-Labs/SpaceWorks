import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { ErrorText } from "../../components/ui";
import type { Channel, WhatsAppTemplate } from "./channelsApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** Approval is provider-owned. Read the staff channel projection after refresh; the template detail route has no methods. */
export function WhatsAppApprovalRefresh({ makerspaceId, disabled, onRefresh }: {
  makerspaceId: number; disabled: boolean; onRefresh: (templates: WhatsAppTemplate[]) => void;
}) {
  const client = useQueryClient();
  const refresh = useMutation({
    mutationFn: async () => {
      const base = `/integrations/makerspace/${makerspaceId}`;
      const result = await staffRequest<{ checked: number; approved: number; unavailable: number }>(
        `${base}/whatsapp/twilio/templates/refresh`, { method: "POST", body: "{}" });
      const saved = await staffRequest<Channel>(`${base}/channels/whatsapp`);
      onRefresh(saved.templates);
      return result;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["notify-contract", makerspaceId, "channels"] }),
  });
  return <div className="grid gap-2">
    <p className="text-sm text-muted">{t`Save template bindings, then refresh their approval from Twilio before connecting or testing.`}</p>
    <button className="desk-button" type="button" disabled={disabled || refresh.isPending} onClick={() => refresh.mutate()}>
      {refresh.isPending ? <><BoxArt size={16} mono />{t`Refreshing approval…`}</> : t`Refresh approval`}</button>
    {refresh.data ? <LiveStatus>{t`${ph({ approved: refresh.data.approved })} of ${ph({ checked: refresh.data.checked })} templates approved.`}{refresh.data.unavailable ? t` Some approvals could not be checked. Try refreshing again.` : ""}</LiveStatus> : null}
    {refresh.error ? <ErrorText message={refresh.error.message}
      onRetry={!disabled && isRetryable(refresh.error) ? () => refresh.mutate() : undefined} /> : null}
  </div>;
}
