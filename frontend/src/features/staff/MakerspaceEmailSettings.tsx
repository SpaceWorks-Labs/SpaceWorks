import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ErrorBlock, SettingsRow } from "../../components/ui";
import { SettingsResetAction } from "./SettingsResetAction";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { staffRequest } from "../../lib/api";
import { type Makerspace, useStaffGet } from "./StaffPanels";
import { EmailTransportFields } from "../deployment/EmailTransportFields";
import { removalNotice } from "../deployment/emailSettings";
import { useEmailSettings } from "../deployment/useEmailSettings";
import { SpaceEmailSender } from "./SpaceEmailSender";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useMemberUnits } from "./units/unitsApi";

type NotificationRecipient = {
  id: number;
  username: string;
  email: string;
  role: "space_manager" | "inventory_manager" | "machine_manager" | "event_manager" | "booking_manager" | "handover" | "technician" | "shop_manager" | "fundraising";
  receives_notifications: boolean;
};


export function MakerspaceEmailSettings({ makerspace }: { makerspace: Makerspace }) {
  // Changing tenants unmounts drafts and in-flight mutation observers with their secrets.
  return <MakerspaceEmailEditor key={makerspace.id} makerspace={makerspace} />;
}

function MakerspaceEmailEditor({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const editor = useEmailSettings(`/admin/makerspace/${makerspace.id}/api-settings`, ["api-settings", makerspace.id], false);
  const errors = placeFieldErrors(editor.save.error, ["smtp_password"]);
  const [recipientChecks, setRecipientChecks] = useState<Record<number, boolean>>({});
  const [recipientsDirty, setRecipientsDirty] = useState(false);
  const recipients = useStaffGet<NotificationRecipient[]>(["notification-recipients", makerspace.id],
    `/admin/makerspace/${makerspace.id}/notification-recipients`);
  // Who gets the space's mail is a whole-space choice: staff limited to a unit read it (decision 2252).
  const readOnly = useMemberUnits(makerspace.id).data?.scoped === true;
  useEffect(() => {
    if (!recipients.data) return;
    setRecipientChecks(Object.fromEntries(recipients.data.map(recipient => [recipient.id, recipient.receives_notifications])));
    setRecipientsDirty(false);
  }, [recipients.data]);
  const saveRecipients = useMutation({
    mutationFn: () =>
      staffRequest<NotificationRecipient[]>(
        `/admin/makerspace/${makerspace.id}/notification-recipients`,
        {
          method: "PATCH",
          body: JSON.stringify({
            recipients: (recipients.data ?? []).map((recipient) => ({
              id: recipient.id,
              receives_notifications:
                recipientChecks[recipient.id] ?? recipient.receives_notifications,
            })),
          }),
        },
      ),
    onSuccess: (updated) => {
      setRecipientChecks(
        Object.fromEntries(
          updated.map((recipient) => [recipient.id, recipient.receives_notifications]),
        ),
      );
      setRecipientsDirty(false);
      queryClient.invalidateQueries({ queryKey: ["notification-recipients", makerspace.id] });
    },
  });

  return <>
    <SettingsQueryState query={editor.settings} resource={t`email settings`}>
      <SettingsRow label={t`Email delivery`} helper={t`Choose the sender address for this makerspace's notifications.`}>
        <div className="@container grid min-w-0 gap-4">
          <EmailTransportFields form={editor.form} onChange={editor.setForm} platform={false}
            disabled={!editor.settings.isSuccess || editor.save.isPending}
            configured={editor.settings.data?.email_provider_configured} passwordSet={editor.settings.data?.smtp_password_set}
            passwordError={errors.on("smtp_password")}
            removes={removalNotice(editor.form, editor.settings.data)} />
          {editor.validation ? <p className="text-sm text-danger">{editor.validation}</p> : null}
          {errors.general ? <p className="text-sm text-danger" role="alert">{errors.general}</p> : null}
          <SettingsEditorActions dirty={editor.dirty} onDiscard={editor.discard} pending={editor.save.isPending}
            disabled={!editor.settings.isSuccess || !!editor.validation}
            /* A changed SMTP setting clears the verified test, so re-read it. */
            onSave={() => editor.save.mutate(undefined, { onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] }); } })} />
          {editor.form.provider === "smtp" ? <SettingsResetAction label={t`Clear SMTP password`}
            consequence={t`Remove the saved SMTP password. Email delivery may stop until a replacement is saved.`}
            pending={editor.clearPassword.isPending} disabled={!editor.settings.data?.smtp_password_set || editor.save.isPending}
            onConfirm={() => editor.clearPassword.mutateAsync()} /> : null}
          {editor.clearPassword.error ? <p className="text-sm text-danger" role="alert">{editor.clearPassword.error.message}</p> : null}
        </div>
      </SettingsRow>
    </SettingsQueryState>
    {/* Parity E-B8 (A19): the own-SMTP test gate and the sender name / reply-to. */}
    <SpaceEmailSender makerspaceId={makerspace.id} />
      <SettingsQueryState query={recipients} resource={t`notification recipients`}><SettingsRow label={t`Notification recipients`} helper={t`Unchecked managers will not receive hardware/printing lifecycle emails for this makerspace.`}><div className="@container grid min-w-0 gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid max-w-2xl gap-2">


          </div>
          <SettingsEditorActions dirty={recipientsDirty} onDiscard={() => { setRecipientChecks(Object.fromEntries((recipients.data ?? []).map(recipient => [recipient.id, recipient.receives_notifications]))); setRecipientsDirty(false); }} pending={saveRecipients.isPending} disabled={!recipients.isSuccess || !recipientsDirty || saveRecipients.isPending || !recipients.data?.length} onSave={() => saveRecipients.mutate()} />
        </div>
        {readOnly ? <p className="text-sm text-warn-ink">{t`Your access is limited to part of this space, so you can read these settings but not change them.`}</p> : null}
        {recipients.isLoading ? <LogoLoader label={t`Loading recipients…`} size={48} className="min-h-16 py-3" /> : null}
        <div className="mt-4 grid gap-2">
          {recipients.data?.map((recipient) => (
            <label
              key={recipient.id}
              className="min-h-11 flex items-start gap-3 rounded-md border border-line bg-surface p-3 text-sm text-ink"
            >
              <input
                className="mt-1 h-4 w-4"
                type="checkbox"
                disabled={readOnly}
                checked={recipientChecks[recipient.id] ?? recipient.receives_notifications}
                onChange={(event) => {
                  setRecipientChecks({
                    ...recipientChecks,
                    [recipient.id]: event.target.checked,
                  });
                  setRecipientsDirty(true);
                }}
              />
              <span>
                <span className="font-semibold">{recipient.username}</span>
                <span className="block text-muted">
                  {recipient.email} · {roleLabel(recipient.role)}
                </span>
              </span>
            </label>
          ))}
        </div>
        {!recipients.isLoading && recipients.data?.length === 0 ? (
          <p className="mt-3 text-sm text-muted">{t`No managers to notify yet.`}</p>
        ) : null}
        {recipients.error ? <ErrorBlock error={isRetryable(recipients.error) ? (new Error(t`Couldn't load notification recipients. Try again.`)) : recipients.error} onRetry={isRetryable(recipients.error) ? () => { void recipients.refetch(); } : undefined} /> : null}
        {saveRecipients.error ? (
          <p role="alert" className="mt-3 text-sm text-danger">{saveRecipients.error.message}</p>
        ) : null}
      </div></SettingsRow></SettingsQueryState>
  </>;
}

function roleLabel(role: NotificationRecipient["role"]) {
  return {
    space_manager: t`Space manager`,
    inventory_manager: t`Inventory manager`,
    machine_manager: t`Machine manager`,
    event_manager: t`Event manager`,
    booking_manager: t`Booking manager`,
    handover: t`Handover`,
    technician: t`Technician`,
    shop_manager: t`Shop manager`,
    fundraising: t`Fundraising`,
  }[role];
}
