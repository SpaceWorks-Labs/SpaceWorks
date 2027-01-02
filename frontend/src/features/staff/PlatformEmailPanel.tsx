import { t } from "@lingui/core/macro";
import { StatusPill } from "../../components/ui";
import { EmailTransportFields } from "../deployment/EmailTransportFields";
import { removalNotice } from "../deployment/emailSettings";
import { useEmailSettings } from "../deployment/useEmailSettings";
import { PlatformConfigurationSection } from "./PlatformConfigurationSection";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { OperationalNoticeSettings } from "./OperationalNoticeSettings";
import { SettingsResetAction } from "./SettingsResetAction";
import { PlatformEmailTest } from "./PlatformEmailTest";

export function PlatformEmailPanel({ embedded = false }: { embedded?: boolean }) {
  const editor = useEmailSettings("/admin/platform/email-settings", ["platform-email"], true);
  const errors = placeFieldErrors(editor.save.error, ["smtp_password"]);
  return <PlatformConfigurationSection title={t`Platform email`}
    subtitle={t`Instance-wide email for authentication, password resets and spaces that inherit platform delivery.`}
    embedded={embedded} state={{ status: editor.settings.isLoading ? "loading" : editor.settings.error ? "error" : "ready",
      error: isRetryable(editor.settings.error) ? (t`Couldn't load platform email. Try again.`) : (editor.settings.error instanceof Error ? editor.settings.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(editor.settings.error) ? () => { void editor.settings.refetch(); } : undefined }}
    save={{ dirty: editor.dirty, pending: editor.save.isPending, error: errors.general,
      disabled: !editor.settings.isSuccess || !!editor.validation || editor.clearPassword.isPending, onDiscard: editor.discard, onSave: () => editor.save.mutate() }}>
    <StatusPill label={editor.settings.data?.email_provider_configured || editor.settings.data?.smtp_host
      ? t`Saved. Send a test to check it` : t`Using deployment configuration`} />
    <PlatformEmailTest unsaved={editor.dirty} />
    <EmailTransportFields form={editor.form} onChange={editor.setForm} platform
      disabled={!editor.settings.isSuccess || editor.save.isPending}
      configured={editor.settings.data?.email_provider_configured} passwordSet={editor.settings.data?.smtp_password_set}
      passwordError={errors.on("smtp_password")}
      removes={removalNotice(editor.form, editor.settings.data)} />
    {editor.settings.data?.smtp_password_set ? <SettingsResetAction label={t`Clear SMTP password`}
      consequence={t`Remove the saved SMTP password. Email delivery may stop until a replacement is saved.`}
      pending={editor.clearPassword.isPending} disabled={editor.save.isPending}
      onConfirm={() => editor.clearPassword.mutateAsync()} /> : null}
    {editor.clearPassword.error ? <p className="text-sm text-danger" role="alert">{editor.clearPassword.error.message}</p> : null}
    <OperationalNoticeSettings value={editor.form.operational_notices}
      disabled={!editor.settings.isSuccess || editor.save.isPending}
      onChange={operational_notices => editor.setForm({ ...editor.form, operational_notices })} />
    {editor.validation ? <p className="text-sm text-danger">{editor.validation}</p> : null}
  </PlatformConfigurationSection>;
}
