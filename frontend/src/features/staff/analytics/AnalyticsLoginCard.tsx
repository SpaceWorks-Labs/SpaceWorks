import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { Callout, ConfirmDialog } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { useCopyText } from "../../../lib/useCopyText";
import {
  type AnalyticsConnection, type AnalyticsCredentials, type AnalyticsScope, useAnalyticsLogin, usesGrafana,
} from "./analyticsApi";
import { downloadGrafanaBundleWithPassword } from "./grafanaApi";

const failure = (error: unknown) => error instanceof StructuredApiError && error.code === "analytics_not_available"
  ? t`Analytics logins are not available on this hosting.`
  : error instanceof StructuredApiError ? error.detail ?? error.message : t`Could not create the login.`;

/** The read-only database login: create, rotate (password shown once) and revoke. */
export function AnalyticsLoginCard({ scope, connection }: { scope: AnalyticsScope; connection: AnalyticsConnection }) {
  const { create, rotate, revoke } = useAnalyticsLogin(scope);
  const [shown, setShown] = useState<AnalyticsCredentials | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  // UX-B: rotating invalidates the password Metabase or Grafana uses right now, so it is confirmed first.
  const [confirmRotate, setConfirmRotate] = useState(false);
  const passwordCopy = useCopyText();
  const [bundleFailed, setBundleFailed] = useState(false);
  const login = connection.login;
  const pending = create.isPending || rotate.isPending || revoke.isPending;
  const error = create.error ?? rotate.error ?? revoke.error;
  const reveal = (credentials: AnalyticsCredentials) => setShown(credentials);

  if (!connection.available) {
    return <Callout size="inline" tone="warn" lead={t`Not available on this hosting.`}
      body={t`The database owner cannot create logins here, so Metabase cannot connect directly. Dashboards you already list still embed.`} />;
  }
  return (
    <div className="grid gap-3">
      {login.role && login.narrow_maker ? (
        <Callout size="inline" tone="warn" lead={t`Rotate this login.`}
          body={t`${ph({ name: login.narrow_maker })} set its password and does not have authority over the whole space. Rotating stops that password working.`} />
      ) : null}
      {login.role ? (
        <dl className="grid gap-1 text-sm sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted">{t`Login`}</dt><dd className="code-text break-all">{login.role}</dd>
          <dt className="text-muted">{t`Database`}</dt>
          <dd className="code-text break-all">{connection.database.host}:{connection.database.port} / {connection.database.database}</dd>
          <dt className="text-muted">{t`Schema`}</dt><dd className="code-text">{connection.database.schema}</dd>
          {!login.exists ? <><dt className="text-muted">{t`State`}</dt><dd>{t`Missing from the database: rotate to recreate it.`}</dd></> : null}
        </dl>
      ) : <p className="text-sm text-muted">{t`No login yet. Metabase connects to the curated views with a read-only login of its own.`}</p>}
      {shown ? (
        <div className="rounded-md border border-line bg-warn-soft p-3">
          <Callout size="inline" tone="warn" lead={t`Copy the password now.`} body={t`It is shown once. Paste these into Metabase as a PostgreSQL database.`} />
          <p className="mt-2 break-all rounded-md border border-line bg-bg p-2 code-text text-xs text-ink">
            {t`user ${ph({ role: shown.role })} · password ${ph({ password: shown.password })} · schema ${ph({ schema: shown.schema })}`}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="desk-button" type="button" onClick={() => void passwordCopy.copy(shown.password)}>{t`Copy password`}</button>
            {usesGrafana(connection.provider) ? (
              <button className="desk-button" type="button"
                onClick={() => void downloadGrafanaBundleWithPassword(scope, shown.password).catch(() => setBundleFailed(true))}>
                {t`Download Grafana bundle with this password`}</button>
            ) : null}
            <button className="desk-button-primary" type="button" onClick={() => setShown(null)}>{t`Done`}</button>
          </div>
          {passwordCopy.message ? <p role={passwordCopy.role} className="mt-2 text-sm text-ink">{passwordCopy.message}</p> : null}
          {bundleFailed ? <p role="alert" className="mt-2 text-sm">{t`The Grafana bundle could not be downloaded. Copy the password instead.`}</p> : null}
        </div>
      ) : null}
      {error ? <Callout size="inline" tone="danger" lead={t`Not done.`} body={failure(error)} /> : null}
      <div className="flex flex-wrap gap-2">
        {login.role ? (
          <>
            <button className="desk-button" type="button" disabled={pending} onClick={() => setConfirmRotate(true)}>{t`Rotate password`}</button>
            <button className="desk-button" type="button" disabled={pending} onClick={() => setConfirmRevoke(true)}>{t`Revoke login`}</button>
          </>
        ) : (
          <button className="desk-button-primary" type="button" disabled={pending} onClick={() => create.mutate(undefined, { onSuccess: reveal })}>{t`Create login`}</button>
        )}
      </div>
      <ConfirmDialog open={confirmRotate} title={t`Rotate the analytics password?`} tone="danger" pending={rotate.isPending}
        message={t`The current password stops working straight away. Metabase or Grafana loses access until you paste the new password in.`}
        confirmLabel={t`Rotate`} onCancel={() => setConfirmRotate(false)}
        onConfirm={() => rotate.mutate(undefined, { onSuccess: reveal, onSettled: () => setConfirmRotate(false) })} />
      <ConfirmDialog open={confirmRevoke} title={t`Revoke the analytics login?`} tone="danger" pending={revoke.isPending}
        message={t`Metabase loses access straight away. You can create a new login later.`}
        confirmLabel={t`Revoke`} onCancel={() => setConfirmRevoke(false)}
        onConfirm={() => revoke.mutate(undefined, { onSettled: () => setConfirmRevoke(false) })} />
    </div>
  );
}
