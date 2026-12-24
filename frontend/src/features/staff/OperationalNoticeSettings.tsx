import { t } from "@lingui/core/macro";
import { useState } from "react";
import { NumberInput } from "../../components/ui/NumberInput";
import type { OperationalNotices } from "../deployment/emailSettings";
import { notificationEventLabel } from "../notifications/notificationEventLabels";
import { OperationalSummaryRecipients } from "./OperationalSummaryRecipients";

const EVENTS = ["delivery_attention_required", "fanout_dead", "backup_failed", "space_backup_failed", "tenant_import_failed",
  "evidence_cleanup_failed", "failure_escalated", "quota_warning", "platform_limit.warning", "platform_limit.reached",
  "space_control_suspended", "space_control_unsuspended", "space_control_read_only", "space_control_read_only_lifted",
  "organization_review_submitted", "organization_review_approved", "organization_review_declined",
  "organization_review_changes_requested", "organization_review_suspended", "organization_review_reactivated",
  "hosting_request_new", "hosting_request_accepted", "hosting_request_created", "hosting_request_rejected"] as const;

export function OperationalNoticeSettings({ value = {}, disabled, onChange }: {
  value?: OperationalNotices; disabled: boolean; onChange: (value: OperationalNotices) => void;
}) {
  const [event, setEvent] = useState<string>(EVENTS[0]);
  const [showRecipients, setShowRecipients] = useState(false);
  const template = value.templates?.[event] ?? {};
  const change = (part: "subject" | "body", text: string) => {
    const next = { ...template };
    if (text.trim()) next[part] = text; else delete next[part];
    const templates = { ...value.templates };
    if (Object.keys(next).length) templates[event] = next; else delete templates[event];
    onChange({ ...value, templates });
  };
  return <fieldset disabled={disabled} className="grid gap-3 rounded-lg border border-line p-4">
    <legend className="px-1 font-semibold">{t`Operational failure alerts`}</legend>
    <p className="text-sm text-muted">{t`The first failure alerts immediately. Tenant failures alert space managers by independent email and inbox. Platform failures and escalations alert platform administrators. Required account security wording is managed separately.`}</p>
    <label className="grid gap-1 text-sm">{t`Failure alert cooldown in hours`}
      <NumberInput min={1} max={24} step={1} value={(value.cooldown_seconds ?? 21600) / 3600}
        onChange={hours => onChange({ ...value, cooldown_seconds: hours * 3600 })} />
    </label>
    <label className="grid gap-1 text-sm">{t`Escalate continuous failures after hours`}
      <NumberInput min={24} max={168} step={1} value={(value.escalation_seconds ?? 86400) / 3600}
        onChange={hours => onChange({ ...value, escalation_seconds: hours * 3600 })} />
    </label>
    <label className="grid gap-1 text-sm">{t`Operational notice`}
      <select className="desk-input" value={event} onChange={change => setEvent(change.target.value)}>
        {EVENTS.map(key => <option key={key} value={key}>{notificationEventLabel(key)}</option>)}
      </select>
    </label>
    <label className="grid gap-1 text-sm">{t`Subject override`}
      <input className="desk-input" maxLength={200} value={template.subject ?? ""} onChange={event => change("subject", event.target.value)} />
    </label>
    <label className="grid gap-1 text-sm">{t`Plain-text message override`}
      <textarea className="desk-input" rows={4} maxLength={10000} value={template.body ?? ""} onChange={event => change("body", event.target.value)} />
    </label>
    <p className="text-xs text-muted">{t`Leave wording blank to use the translated default. Tenant operational wording uses each space's template editor.`}</p>
    <p className="text-xs text-muted">{t`Safe placeholders:`} <code>{"{makerspace_name}, {threshold}, {quota_key}, {period}"}</code></p>
    <p className="text-xs text-muted">{t`Keep the original governance notice with this placeholder:`} <code>{"{message}"}</code></p>
    <p className="text-xs text-muted">{t`Quota mail stays immediate, once at 80% and 100% per key and period.`}</p>
    <button type="button" className="desk-button justify-self-start" aria-expanded={showRecipients} onClick={() => setShowRecipients(!showRecipients)}>{t`Choose summary recipients`}</button>
    {showRecipients ? <OperationalSummaryRecipients value={value} disabled={disabled}
      onChange={next => onChange({ ...value, space_summaries: next.space_summaries })} /> : null}
  </fieldset>;
}
