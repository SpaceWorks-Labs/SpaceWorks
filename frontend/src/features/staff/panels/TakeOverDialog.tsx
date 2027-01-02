import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ui";
import type { ReportSchedule, TakeOverConfirmation } from "./reportSchedulesApi";

type Item = { key: string; label: string };

/** The new owner confirms each recipient and the room; nothing is ticked beforehand for a report with names. */
export function TakeOverDialog({ schedule, roomLabel, pending, error, onConfirm, onCancel }: {
  schedule: ReportSchedule;
  roomLabel: string | null;
  pending: boolean;
  error: unknown;
  onConfirm: (confirmation: TakeOverConfirmation) => void;
  onCancel: () => void;
}) {
  const drops = schedule.take_over_drops ?? [];
  const emails = schedule.recipient_emails.filter((email) => !drops.includes(email.trim().toLowerCase()));
  const roles = schedule.recipient_roles ?? [];
  const actions = schedule.recipient_actions ?? [];
  const items: Item[] = [
    ...emails.map((email) => ({ key: `email:${email}`, label: email })),
    ...roles.map((role) => ({ key: `role:${role}`, label: t`Everyone with the role ${ph({ role })}` })),
    ...actions.map((action) => ({ key: `action:${action}`, label: t`Everyone who may ${ph({ action })}` })),
    ...(schedule.destination === null ? [] : [{ key: "room", label: t`Chat room ${ph({ room: roomLabel ?? "" })}` }]),
  ];
  const [ticked, setTicked] = useState<Set<string>>(
    () => new Set(schedule.holds_names === false ? items.map((item) => item.key) : []));
  const toggle = (key: string) => setTicked((current) => {
    const next = new Set(current);
    if (!next.delete(key)) next.add(key);
    return next;
  });
  const confirm = () => onConfirm({
    recipient_emails: emails.filter((email) => ticked.has(`email:${email}`)),
    recipient_roles: roles.filter((role) => ticked.has(`role:${role}`)),
    recipient_actions: actions.filter((action) => ticked.has(`action:${action}`)),
    destination: ticked.has("room") ? schedule.destination : null,
  });

  return (
    <ConfirmDialog
      open
      title={t`Take over this scheduled report`}
      message={t`Later runs are built with your access. Tick each recipient who should keep receiving it; the others are removed. With nobody ticked it stays paused.`}
      confirmLabel={t`Take over`}
      pending={pending}
      error={error}
      onConfirm={confirm}
      onCancel={onCancel}
    >
      <ul className="mt-3 space-y-2">
        {items.map((item) => (
          <li key={item.key}>
            <label className="flex items-start gap-2 break-all text-sm text-ink">
              <input type="checkbox" checked={ticked.has(item.key)} onChange={() => toggle(item.key)} />
              <span>{item.label}</span>
            </label>
          </li>
        ))}
      </ul>
      {drops.length ? (
        <p className="mt-3 break-all text-sm text-muted">{t`Removed in any case (the previous owner or platform staff): ${ph({ addresses: drops.join(", ") })}`}</p>
      ) : null}
    </ConfirmDialog>
  );
}
