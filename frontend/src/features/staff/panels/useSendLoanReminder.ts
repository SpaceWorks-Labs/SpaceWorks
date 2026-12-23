import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Action } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import type { HardwareRequest } from "./Queues";

/** persona-fx-lending F9 (decision 2131): "Send reminder" on an overdue loan; one per loan per 24 hours. */
export function useSendLoanReminder(makerspaceId: number, enabled: boolean) {
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (row: HardwareRequest) => staffRequest<{ sent: number[]; not_sent: number[] }>(
      `/admin/makerspace/${makerspaceId}/requests/send-reminders`, { method: "POST", body: JSON.stringify({ request_ids: [row.id] }) }),
    onSuccess: (result, row) => {
      queryClient.invalidateQueries({ queryKey: ["request-timeline", row.id] });
      toast(result.sent.length ? t`Reminder sent for request #${ph({ id: row.id })}.`
        : t`No reminder could be sent for request #${ph({ id: row.id })}: the borrower has no channel that accepts it.`, { tone: result.sent.length ? "success" : "error" });
    },
    onError: (error) => toast(error instanceof Error ? error.message : t`The reminder was not sent.`, { tone: "error" }),
  });
  return (row: HardwareRequest): Action[] => enabled
    ? [{ label: t`Send reminder`, onClick: () => send.mutate(row), disabled: send.isPending }] : [];
}
