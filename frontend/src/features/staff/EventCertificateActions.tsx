import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { opsStatusLabel } from "./opsPresentation";
import { ConfirmDialog, StatusBadge } from "../../components/ui";
import {
  useCertificateAction,
  useCertificateDownload,
  type CertificateSummary,
} from "./eventFeedbackApi";
import { eventErrorText } from "./eventUi";
import { startDownload } from "../../lib/unsavedWork";

export function EventCertificateActions({ certificate, eventId, makerspaceId }: {
  certificate: CertificateSummary;
  eventId: number;
  makerspaceId: number;
}) {
  const download = useCertificateDownload(eventId, makerspaceId);
  const revoke = useCertificateAction(eventId, makerspaceId, "revoke");
  const reissue = useCertificateAction(eventId, makerspaceId, "reissue");
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const error = download.error || revoke.error || reissue.error;
  const downloadLabel = certificate.status === "active" ? t`Download` : t`Prepare certificate`;
  return <div className="mt-3">
    <div className="flex flex-wrap items-center gap-2">
      <StatusBadge status={certificate.status} label={opsStatusLabel(certificate.status)} />
      <span className="tabular-nums text-xs">{t`Certificate r${ph({ revision: certificate.revision })}`}</span>
      {certificate.status === "active" || certificate.status === "pending" || certificate.status === "failed" ? <button className="desk-button" type="button" disabled={download.isPending} onClick={() => download.mutate(certificate.id, {
        // line-web-02-r4 F8: useCertificateDownload already ran safeStorageUrl and threw on a refusal, so it
        // reaches the alert below instead of doing nothing.
        onSuccess: (result) => startDownload(result.url),
      })}>{downloadLabel}</button> : null}
      {certificate.status === "active" ? <button className="desk-button-danger" type="button" disabled={revoke.isPending} onClick={() => setConfirmRevoke(true)}>{t`Revoke`}</button> : null}
      {certificate.status === "revoked" ? <button className="desk-button-success" type="button" disabled={reissue.isPending} onClick={() => reissue.mutate(certificate.id)}>{t`Reissue`}</button> : null}
    </div>
    <ConfirmDialog open={confirmRevoke} tone="danger" title={t`Revoke this certificate?`}
      message={t`Certificate r${ph({ revision: certificate.revision })} stops being valid for everyone who holds it. You can reissue it later.`}
      confirmLabel={t`Revoke`} pending={revoke.isPending} onCancel={() => setConfirmRevoke(false)}
      onConfirm={() => revoke.mutate(certificate.id, { onSettled: () => setConfirmRevoke(false) })} />
    {error ? <p className="mt-2 text-sm text-danger" role="alert">{eventErrorText(error)}</p> : null}
  </div>;
}
