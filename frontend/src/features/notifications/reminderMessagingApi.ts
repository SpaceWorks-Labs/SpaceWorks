import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";

export type ReminderWording = { email_subject: string; email_body: string; short_text: string };
export type ReminderKind = { key: string; label: string; event: string; defaults: ReminderWording; custom: ReminderWording | null };
export type ReminderRouting = { fallback_order: string[]; grace_ending_enabled: boolean;
  payment_pending_after_hours: number; application_waiting_after_days: number };
export type ReminderSettings = { routing: ReminderRouting; available_channels: string[]; placeholders: string[];
  kinds: ReminderKind[]; whatsapp_note: string;
  /** False for staff limited to a unit: they read these settings, the server refuses their changes. */
  can_edit?: boolean };
export type ReminderSettingsWrite = { routing?: Partial<ReminderRouting>; wording?: Record<string, ReminderWording> };
export type ReminderPreview = { subject: string; body: string; short_text: string;
  sms: { segments: number; encoding: "gsm7" | "ucs2"; sent_text: string; truncated: boolean } };

export const reminderKey = (makerspaceId: number) => ["reminder-messaging", makerspaceId] as const;
const url = (makerspaceId: number) => `/admin/makerspace/${makerspaceId}/reminder-messaging`;

export function useReminderSettings(makerspaceId: number) {
  return useQuery({ queryKey: reminderKey(makerspaceId), queryFn: () => staffRequest<ReminderSettings>(url(makerspaceId)) });
}

export function useSaveReminderSettings(makerspaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ReminderSettingsWrite) =>
      staffRequest<ReminderSettings>(url(makerspaceId), { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: data => client.setQueryData(reminderKey(makerspaceId), data),
  });
}

export function previewReminder(makerspaceId: number, body: ReminderWording & { kind: string }) {
  return staffRequest<ReminderPreview>(`${url(makerspaceId)}/preview`, { method: "POST", body: JSON.stringify(body) });
}
