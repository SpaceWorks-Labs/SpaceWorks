import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { Callout, RelativeTime } from "../../../components/ui";
import { FlowLayout } from "../../../components/layouts";
import type { EnrollmentGrant } from "../devicesApi";

export function DeviceEnrollmentModal({ grant, onClose }: { grant: EnrollmentGrant; onClose: () => void }) {
  const [copyState, setCopyState] = useState("");
  const [copied, setCopied] = useState(false);
  return <FlowLayout presentation="dialog" open title={t`One-time device enrollment`} state={{ status: "ready" }} steps={[]} current="token"
    onCancel={onClose} leaveGuard={copied ? undefined : t`This token cannot be shown again. If you have not copied it, you will need to issue a new one.`} footer={{ next: { label: t`I’ve copied it`, onClick: onClose } }} work={<div className="grid gap-4">
    <Callout size="inline" tone="warn" lead={t`Copy this now.`} body={t`It won’t be shown again.`} />
    <p>{t`Copy this bearer token to the device now. Closing discards it; it cannot be read again.`}</p>
    <p className="text-sm text-muted"><Trans>Purpose: {ph({ purpose: grant.purpose })} · Expires <RelativeTime date={grant.expires_at} inline /></Trans></p>
    <label>{t`Enrollment identifier`}<input className="desk-input block w-full" readOnly value={grant.enrollment_id} /></label>
    <label>{t`Enrollment token`}<textarea className="desk-input block min-h-32 w-full bg-ink text-panel tabular-nums slashed-zero tracking-wide" readOnly value={grant.token} /></label>
    <button className="desk-button mt-3" onClick={async () => {
      try { await navigator.clipboard.writeText(JSON.stringify(grant)); setCopied(true); setCopyState(t`Enrollment copied. Clear your clipboard after use.`); }
      catch { setCopyState(t`Copy unavailable. Select and copy the identifier and token manually.`); }
    }}>{t`Copy enrollment`}</button>
    <p role="status">{copyState}</p>
  </div>} />;
}
