import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Action } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import type { HardwareRequest } from "./Queues";

type ReminderResult = {
  sent: number[]; waiting: number[]; not_sent: number[];
  reasons: Record<string, "no_contact" | "no_email" | "cannot_receive">;
};

/** Only what is true: sent, waiting to be sent, or nobody could be reached and why. */
function announce(result: ReminderResult, id: number) {
  if (result.sent.includes(id)) return toast(t`Reminder sent for request #${ph({ id })}.`, { tone: "success" });
  if (result.waiting.includes(id)) return toast(t`Reminder for request #${ph({ id })} is waiting to be sent.`, { tone: "success" });
  const reason = result.reasons[String(id)];
  const why = reason === "no_contact" ? t`The borrower has no confirmed contact details.`
    : reason === "no_email" ? t`The borrower has no email address or other channel.`
      : t`Reminders are switched off, or the borrower's address cannot receive them.`;
  return toast(t`Nobody could be reached for request #${ph({ id })}. ${ph({ why })}`, { tone: "error" });
}

/** persona-fx-lending F9 (decision 2131): "Send reminder" on an overdue loan; one per loan per 24 hours. */
export function useSendLoanReminder(makerspaceId: number, enabled: boolean) {
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (row: HardwareRequest) => staffRequest<ReminderResult>(
      `/admin/makerspace/${makerspaceId}/requests/send-reminders`, { method: "POST", body: JSON.stringify({ request_ids: [row.id] }) }),
    onSuccess: (result, row) => {
      queryClient.invalidateQueries({ queryKey: ["request-timeline", row.id] });
      announce(result, row.id);
    },
    onError: (error) => toast(error instanceof Error ? error.message : t`The reminder was not sent.`, { tone: "error" }),
  });
  return (row: HardwareRequest): Action[] => enabled
    ? [{ label: t`Send reminder`, onClick: () => send.mutate(row), disabled: send.isPending }] : [];
}
