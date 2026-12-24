import { t } from "@lingui/core/macro";
import { useMemo, useEffect, useState } from "react";

import { Callout, EmptyState } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { AnalyticsSettings } from "./AnalyticsSettings";
import { PublicFirebaseSettings } from "./PublicFirebaseSettings";
import { GrafanaViewer } from "./GrafanaViewer";
import { WebTelemetrySettings } from "./WebTelemetrySettings";
import { type AnalyticsScope, useAnalyticsEmbed, useAnalyticsSummary, usesGrafana, usesMetabase } from "./analyticsApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

const errorText = (error: unknown, fallback: string) =>
  error instanceof StructuredApiError ? error.detail ?? error.message : fallback;

/** True once a signed address has run out: the open frame keeps what it shows, but its filters stop answering. */
function useExpired(expiresAt: string | undefined) {
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    setExpired(false);
    const left = expiresAt ? new Date(expiresAt).getTime() - Date.now() : Number.NaN;
    if (Number.isNaN(left)) return;
    const timer = window.setTimeout(() => setExpired(true), Math.max(0, left));
    return () => window.clearTimeout(timer);
  }, [expiresAt]);
  return expired;
}

/** Lane L25 (#163B): the space's (or the platform's) Metabase dashboards, embedded through a
 *  server-signed URL that expires after ten minutes, and (decision 263) its Grafana
 *  dashboards when the chosen tool includes Grafana. Managers also see the connection. */
export function AnalyticsPanel({ scope }: { scope: AnalyticsScope }) {
  const summary = useAnalyticsSummary(scope);
  const [selected, setSelected] = useState<number | null>(null);
  const [managing, setManaging] = useState(false);
  const dashboards = useMemo(() => summary.data?.dashboards ?? [], [summary.data]);
  useEffect(() => {
    if (selected === null || !dashboards.some((entry) => entry.id === selected)) setSelected(dashboards[0]?.id ?? null);
  }, [dashboards, selected]);
  const metabase = usesMetabase(summary.data?.provider);
  const embed = useAnalyticsEmbed(
    scope, summary.data?.configured && metabase && summary.data.can_open !== false ? selected : null);
  const expired = useExpired(embed.data?.expires_at);
  const title = scope.kind === "platform" ? t`Platform analytics` : t`Analytics`;

  if (summary.isLoading) return <section className="desk-panel p-5"><LogoLoader size={48} className="min-h-40 py-3" /></section>;
  if (summary.error || !summary.data) {
    return <section className="desk-panel p-5"><Callout size="panel" tone="danger" lead={isRetryable(summary.error) ? t`Analytics could not load.` : errorText(summary.error, t`This content is no longer available for your access.`)}
      body={errorText(summary.error, t`Try again in a moment.`)} />
      {isRetryable(summary.error) ? <button type="button" className="desk-button" onClick={() => { void summary.refetch(); }}>{t`Retry`}</button> : null}{scope.kind === "platform" ? <PublicFirebaseSettings /> : null}</section>;
  }
  const data = summary.data;
  return (
    <section className="desk-panel grid min-w-0 gap-4 p-5" aria-labelledby="analytics-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="title-panel" id="analytics-title">{title}</h1>
        {data.can_manage ? (
          <button className="desk-button" type="button" aria-expanded={managing} onClick={() => setManaging((open) => !open)}>
            {managing ? t`Close connection settings` : t`Connection settings`}
          </button>
        ) : null}
      </div>
      {managing && data.can_manage ? <><AnalyticsSettings scope={scope} /><WebTelemetrySettings key={scope.kind === "platform" ? "platform" : `space:${scope.makerspaceId}`} scope={scope} /></> : null}
      {scope.kind === "platform" ? <PublicFirebaseSettings /> : !(managing && data.can_manage) ? null : <p className="text-sm text-muted">{t`Ask a platform administrator to configure Firebase web notifications.`}</p>}
      {!metabase ? null : data.can_open === false ? (
        <EmptyState message={t`Dashboards cover the whole space, so staff limited to a unit cannot open them.`} />
      ) : !data.configured || dashboards.length === 0 ? (
        <EmptyState message={data.can_manage
          ? t`Connect Metabase and list the dashboards to show here. Open Connection settings to start.`
          : t`No dashboards yet. Ask your Space Manager to connect Metabase.`} />
      ) : (
        <>
          {dashboards.length > 1 ? (
            <div className="flex flex-wrap gap-2" role="group" aria-label={t`Dashboards`}>
              {dashboards.map((entry) => (
                <button key={entry.id} type="button" aria-pressed={entry.id === selected}
                  className={entry.id === selected ? "desk-button-primary" : "desk-button"}
                  onClick={() => setSelected(entry.id)}>{entry.title}</button>
              ))}
            </div>
          ) : null}
          {embed.error ? (
            <><Callout size="inline" tone="danger" lead={t`This dashboard could not open.`}
              body={errorText(embed.error, t`Check the Metabase connection.`)} />
              {isRetryable(embed.error) ? <button type="button" className="desk-button" onClick={() => { void embed.refetch(); }}>{t`Retry`}</button> : null}</>
          ) : !embed.data ? <LogoLoader size={48} className="min-h-96 py-3" /> : (
            <div className="grid gap-2">
              <iframe className="h-[70vh] min-h-96 w-full rounded-xl border border-line bg-bg" src={embed.data.url}
                title={dashboards.find((entry) => entry.id === selected)?.title ?? t`Dashboard`}
                referrerPolicy="no-referrer" sandbox="allow-scripts allow-same-origin allow-popups allow-downloads" />
              {expired ? <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
                <span>{t`This dashboard has been open for a while, so its filters may stop working. Reloading resets them.`}</span>
                <button type="button" className="desk-button" disabled={embed.isFetching} onClick={() => { void embed.refetch(); }}>{t`Reload dashboard`}</button>
              </div> : <a className="text-sm text-muted underline" href={embed.data.url} target="_blank" rel="noreferrer noopener">
                {t`Open this dashboard in a new tab`}</a>}
            </div>
          )}
        </>
      )}
      {usesGrafana(data.provider) ? <GrafanaViewer scope={scope} /> : null}
    </section>
  );
}
