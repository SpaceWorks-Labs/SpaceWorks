import { ph, t } from "@lingui/core/macro";
import { StatusPill } from "../../components/ui";

export const dueOptions = () => [["upcoming", t`Upcoming`], ["due_today", t`Due today`], ["overdue", t`Overdue`]] as const;

export function PaymentDueBadge({ payment }: { payment: { due_date?: string | null; due_state?: string } }) {
  if (!payment.due_date) return null;
  const state = dueOptions().find(([key]) => key === payment.due_state)?.[1];
  // due_date is already the owning makerspace's day. Browser timezone conversion
  // would shift dates for members travelling or viewing a collaborative event.
  return <StatusPill label={state ? `${state} · ${payment.due_date}` : t`Due ${ph({ dueDate: payment.due_date })}`} tone={payment.due_state === "overdue" ? "danger" : payment.due_state === "due_today" ? "warn" : "neutral"} />;
}
