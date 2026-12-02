import { t } from "@lingui/core/macro";
import { StatusPill } from "../../components/ui";
import { EmailTransportFields } from "../deployment/EmailTransportFields";
import { useEmailSettings } from "../deployment/useEmailSettings";
import { PlatformConfigurationSection } from "./PlatformConfigurationSection";
import { isRetryable } from "../../lib/api/errors";
import { OperationalNoticeSettings } from "./OperationalNoticeSettings";

export function PlatformEmailPanel({ embedded = false }: { embedded?: boolean }) {
  const editor = useEmailSettings("/admin/platform/email-settings", ["platform-email"], true);
  return <PlatformConfigurationSection title={t`Platform email`}
    subtitle={t`Instance-wide email for authentication, password resets and spaces that inherit platform delivery.`}
    embedded={embedded} state={{ status: editor.settings.isLoading ? "loading" : editor.settings.error ? "error" : "ready",
      error: isRetryable(editor.settings.error) ? (t`Couldn't load platform email. Try again.`) : (editor.settings.error instanceof Error ? editor.settings.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(editor.settings.error) ? () => { void editor.settings.refetch(); } : undefined }}
    save={{ dirty: editor.dirty, pending: editor.save.isPending, error: editor.save.error?.message,
      disabled: !editor.settings.isSuccess || !!editor.validation, onDiscard: editor.discard, onSave: () => editor.save.mutate() }}>
    <StatusPill label={editor.settings.data?.email_provider_configured || editor.settings.data?.smtp_host
      ? t`Configuration saved; verify delivery with your provider` : t`Using deployment configuration`} />
    <EmailTransportFields form={editor.form} onChange={editor.setForm} platform
      disabled={!editor.settings.isSuccess || editor.save.isPending}
      configured={editor.settings.data?.email_provider_configured} passwordSet={editor.settings.data?.smtp_password_set} />
    <OperationalNoticeSettings value={editor.form.operational_notices}
      disabled={!editor.settings.isSuccess || editor.save.isPending}
      onChange={operational_notices => editor.setForm({ ...editor.form, operational_notices })} />
    {editor.validation ? <p className="text-sm text-danger">{editor.validation}</p> : null}
  </PlatformConfigurationSection>;
}
