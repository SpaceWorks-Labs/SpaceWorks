import { ph, t } from "@lingui/core/macro";
import { useId, useMemo, useState, type FormEvent } from "react";

import { Callout } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { placeFieldErrors } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import { AnalyticsLoginCard } from "./AnalyticsLoginCard";
import { AnalyticsProviderChoice } from "./AnalyticsProviderChoice";
import { GrafanaSettings } from "./GrafanaSettings";
import { TELEMETRY_DOCS_URL } from "./TelemetryProviderHelp";
import {
  type AnalyticsDashboard, type AnalyticsScope, useAnalyticsConnection, useUpdateAnalyticsConnection, usesGrafana,
  usesMetabase,
} from "./analyticsApi";
import { toast } from "../../../components/ui/toastStore";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { LogoLoader } from "../../../components/LogoLoader";
import { parseIntegerDraft } from "../../../lib/integerDraft";

type DashboardDraft = { id: string; title: string };
const toDraft = (rows: AnalyticsDashboard[]): DashboardDraft[] => rows.map((row) => ({ id: String(row.id), title: row.title }));

/** Space Manager (or superadmin): the Metabase URL, the write-only embedding secret, the
 *  dashboards to list, the member-details switch and the read-only database login. */
export function AnalyticsSettings({ scope }: { scope: AnalyticsScope }) {
  const connection = useAnalyticsConnection(scope, true);
  const update = useUpdateAnalyticsConnection(scope);
  // Creating the login or switching the tool refetches the connection: typed values survive that.
  const { value: url, loaded: loadedUrl, set: setUrl, saved: savedUrl } = useServerDraft(connection.data?.metabase_url ?? "");
  const [secret, setSecret] = useState("");
  const storedDashboards = useMemo(() => toDraft(connection.data?.dashboards ?? []), [connection.data]);
  const { value: dashboards, loaded: loadedDashboards, set: setDashboards, saved: savedDashboards } = useServerDraft(storedDashboards);
  const { value: details, loaded: loadedDetails, set: setDetails, saved: savedDetails } = useServerDraft(Boolean(connection.data?.show_member_details));
  const [incomplete, setIncomplete] = useState(false);
  const errorIds = useId();

  if (connection.isLoading) return <LogoLoader size={48} className="min-h-40 py-3" />;
  if (connection.error || !connection.data) {
    return <Callout size="inline" tone="danger" lead={t`Connection settings could not load.`}
      body={connection.error instanceof StructuredApiError ? connection.error.message : t`Try again.`} />;
  }
  const data = connection.data;
  // UX-B: a 400 sits on the field it names; anything else (the dashboard list, a refusal) stays in the alert.
  const placed = placeFieldErrors(update.error, ["metabase_url", "embed_secret"],
    update.error instanceof StructuredApiError ? "" : t`Try again.`);
  const wire = wireFieldErrors(placed.on, errorIds);
  // A row counts once its number box holds something; `submit` refuses one whose number is missing or unreadable.
  const numberMissing = (row: DashboardDraft) => row.id.trim() ? parseIntegerDraft(row.id, 1).value === null : Boolean(row.title.trim());
  const rowsOf = (rows: DashboardDraft[]) => rows.filter((row) => row.id.trim()).map((row) => ({ id: parseIntegerDraft(row.id, 1).value ?? Number.NaN, title: row.title.trim() }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // An empty row is only leftover; a titled row without its number would vanish, so it is asked for instead.
    const missingNumber = dashboards.some(numberMissing);
    setIncomplete(missingNumber);
    if (missingNumber || update.isPending) return;
    update.mutate({
      ...changedOnly({ metabase_url: url, dashboards: rowsOf(dashboards) }, { metabase_url: loadedUrl, dashboards: rowsOf(loadedDashboards) }),
      ...(secret ? { embed_secret: secret } : {}),
      ...(scope.kind === "space" && details !== loadedDetails ? { show_member_details: details } : {}),
    }, { onSuccess: () => { setSecret(now => now === secret ? "" : now); savedUrl(url); savedDashboards(dashboards); savedDetails(details); toast(t`Metabase connection saved.`); } });
  };
  const setRow = (index: number, change: Partial<DashboardDraft>) =>
    setDashboards((rows) => rows.map((row, at) => (at === index ? { ...row, ...change } : row)));

  return (
    <div className="grid gap-5 rounded-xl border border-line p-4">
      <p className="text-sm text-muted">{t`Web telemetry providers that load a vendor script, such as GA4 and Microsoft Clarity, work only after the operator adds their origins to the content security policy allow-list (WEB_TELEMETRY_ALLOWED_ORIGINS). A space setting alone never widens it.`}{" "}
        <a className="desk-link" href={TELEMETRY_DOCS_URL} target="_blank" rel="noreferrer">{t`Provider guide ↗`}</a></p>
      <AnalyticsProviderChoice scope={scope} value={data.provider ?? "metabase"} />
      {usesMetabase(data.provider) ? <form className="grid gap-3" onSubmit={submit} aria-label={t`Metabase connection`}>
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Metabase site URL`}<input className="desk-input" type="url" placeholder="https://metabase.example.org" value={url}
            onChange={(event) => setUrl(event.target.value)} {...wire("metabase_url").control} />{wire("metabase_url").message}
        </label>
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Embedding secret key `}{data.embed_secret_set ? <span className="font-normal text-muted">{t`(set; leave blank to keep)`}</span> : null}
          <input className="desk-input" type="password" autoComplete="off" value={secret}
            onChange={(event) => setSecret(event.target.value)} {...wire("embed_secret").control} />{wire("embed_secret").message}
        </label>
        <fieldset className="grid gap-2">
          <legend className="text-sm font-semibold text-ink">{t`Dashboards to show`}</legend>
          {dashboards.map((row, index) => (
            <div className="flex flex-wrap items-end gap-2" key={index}>
              <label className="grid gap-1 text-sm">{t`Number`}<input className="desk-input w-28" inputMode="numeric" value={row.id} aria-label={t`Dashboard ${ph({ number: index + 1 })} number`}
                  aria-invalid={(incomplete && numberMissing(row)) || undefined}
                  aria-describedby={incomplete && numberMissing(row) ? `${errorIds}-number` : undefined}
                  onChange={(event) => setRow(index, { id: event.target.value })} />
              </label>
              <label className="grid min-w-48 flex-1 gap-1 text-sm">{t`Title`}<input className="desk-input" value={row.title} maxLength={120} aria-label={t`Dashboard ${ph({ number: index + 1 })} title`}
                  onChange={(event) => setRow(index, { title: event.target.value })} />
              </label>
              <button className="desk-button" type="button" onClick={() => setDashboards((rows) => rows.filter((_, at) => at !== index))}>{t`Remove`}</button>
            </div>
          ))}
          <div><button className="desk-button" type="button" onClick={() => setDashboards((rows) => [...rows, { id: "", title: "" }])}>{t`Add dashboard`}</button></div>
          {incomplete ? <p id={`${errorIds}-number`} role="alert" className="text-sm text-danger">{t`Give every dashboard its number from Metabase, or remove the row.`}</p> : null}
        </fieldset>
        {scope.kind === "space" ? (
          <label className="flex items-start gap-2 text-sm text-ink">
            <input type="checkbox" checked={details} onChange={(event) => setDetails(event.target.checked)} />
            <span>{t`Show member names and emails in the analytics views. Off keeps them masked; every other view only ever names a member by number.`}</span>
          </label>
        ) : <p className="text-sm text-muted">{t`The platform views cover every space and never include member names or emails.`}</p>}
        {placed.general ? <div role="alert"><Callout size="inline" tone="danger" lead={t`Not saved.`} body={placed.general} /></div> : null}
        <div><button className="desk-button-primary" type="submit" disabled={update.isPending}>{t`Save connection`}</button></div>
      </form> : null}
      {usesGrafana(data.provider) ? <GrafanaSettings scope={scope} /> : null}
      <section className="grid gap-2" aria-label={t`Database login`}>
        <h2 className="title-section">{t`Read-only database login`}</h2>
        <p className="text-sm text-muted">{t`Views version ${ph({ viewsVersion: data.views_version })}. Metabase and Grafana see only the curated views in schema ${ph({ schema: data.database.schema })}.`}</p>
        {data.views_failed?.length ? <div role="alert">
          <Callout size="inline" tone="warn" lead={t`Some analytics views could not be rebuilt.`} body={data.views_failed.join(", ")} />
        </div> : null}
        <AnalyticsLoginCard scope={scope} connection={data} />
      </section>
    </div>
  );
}
