import { ph, t } from "@lingui/core/macro";
import { useId, useState, type FormEvent } from "react";

import { Callout, ErrorText } from "../../../components/ui";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import type { AnalyticsScope } from "./analyticsApi";
import { GrafanaDashboardsEditor, lacksUid } from "./GrafanaDashboardsEditor";
import { GrafanaTokenCard } from "./GrafanaTokenCard";
import { GrafanaToolsCard } from "./GrafanaToolsCard";
import { type GrafanaDashboardEntry, useGrafanaConnection, useGrafanaMutations } from "./grafanaApi";
import { toast } from "../../../components/ui/toastStore";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { LogoLoader } from "../../../components/LogoLoader";

const message = (error: unknown) => error instanceof StructuredApiError ? error.message : t`Try again.`;

/** Space Manager (or the superadmin for the platform): the Grafana URL, organization,
 *  write-only token, dashboards to show, connection test and the provisioning bundle. */
export function GrafanaSettings({ scope }: { scope: AnalyticsScope }) {
  return <GrafanaConnectionEditor key={scope.kind === "space" ? scope.makerspaceId : scope.kind} scope={scope} />;
}

const NO_DASHBOARDS: GrafanaDashboardEntry[] = [];

function GrafanaConnectionEditor({ scope }: { scope: AnalyticsScope }) {
  const connection = useGrafanaConnection(scope);
  const { update } = useGrafanaMutations(scope);
  const errorIds = useId();
  // Saving the token or creating the login refetches the connection: typed values survive that.
  const { value: url, loaded: loadedUrl, set: setUrl, saved: savedUrl } = useServerDraft(connection.data?.grafana_url ?? "");
  const { value: orgId, loaded: loadedOrgId, set: setOrgId, saved: savedOrgId } = useServerDraft(String(connection.data?.org_id ?? 1));
  const { value: dashboards, loaded: loadedDashboards, set: setDashboards, saved: savedDashboards } = useServerDraft(connection.data?.dashboards ?? NO_DASHBOARDS);
  const [submittedRows, setSubmittedRows] = useState<number[]>([]);
  const [incomplete, setIncomplete] = useState(false);

  if (connection.isLoading) return <LogoLoader size={48} className="min-h-40 py-3" />;
  if (!connection.data || (connection.error instanceof StructuredApiError && connection.error.status < 500)) {
    return <Callout size="inline" tone="danger" lead={t`Grafana settings could not load.`} body={message(connection.error)} />;
  }
  const data = connection.data;
  const error = update.error;
  const failedPatch = update.variables;
  const retryable = error instanceof StructuredApiError ? error.status >= 500 : isRetryable(error);
  const placed = placeFieldErrors(error, ["grafana_url", "org_id", "dashboards"], message(error));
  const wire = wireFieldErrors(placed.on, errorIds);
  const urlError = wire("grafana_url");
  const orgError = wire("org_id");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (update.isPending) return;
    // A row with content but no UID would vanish on save: it is named instead, and nothing is sent.
    const unfinished = dashboards.some(lacksUid);
    setIncomplete(unfinished);
    if (unfinished) { update.reset(); return; }
    const submitted = dashboards.flatMap((row, index) => row.uid.trim() ? [{ row, index }] : []);
    setSubmittedRows(submitted.map(({ index }) => index));
    const bodyOf = (address: string, organization: string, rows: typeof dashboards) => ({
      grafana_url: address.trim(),
      org_id: Number(organization) || 1,
      dashboards: rows.filter(row => row.uid.trim()).map(row => ({
        uid: row.uid.trim(), title: row.title.trim(), mode: row.mode,
        public_token: row.mode === "public" ? row.public_token.trim() : "",
      })),
    });
    update.mutate(changedOnly(bodyOf(url, orgId, dashboards), bodyOf(loadedUrl, loadedOrgId, loadedDashboards)), { onSuccess: () => { savedUrl(url); savedOrgId(orgId); savedDashboards(dashboards); toast(t`Grafana connection saved.`); } });
  };

  return (
    <section className="grid gap-5 rounded-xl border border-line p-4" aria-labelledby={`grafana-title-${scope.kind}`}>
      <h2 className="title-section" id={`grafana-title-${scope.kind}`}>{t`Grafana`}</h2>
      <form className="grid gap-3" onSubmit={submit} aria-label={t`Grafana connection`}>
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Grafana URL`}
          <span className="font-normal text-muted">{t`The address of your Grafana, for example https://grafana.example.org.`}</span>
          <input className="desk-input" type="url" placeholder="https://grafana.example.org" value={url}
            {...urlError.control} onChange={(event) => setUrl(event.target.value)} />
        </label>
        {urlError.message}
        {scope.kind === "space" && !data.private_hosts_allowed ? (
          <p className="text-sm text-muted">{t`A Grafana on a private or local address works only after the operator allows it.`}</p>
        ) : null}
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Organization ID`}
          <span className="font-normal text-muted">{t`The Grafana organization that holds these dashboards. Usually 1.`}</span>
          <input className="desk-input w-28" inputMode="numeric" value={orgId}
            {...orgError.control} onChange={(event) => setOrgId(event.target.value.replace(/\D/g, ""))} />
        </label>
        {orgError.message}
        <GrafanaDashboardsEditor rows={dashboards} disabled={update.isPending}
          error={error instanceof StructuredApiError && error.status === 400 ? error.body.dashboards : undefined}
          message={placed.on("dashboards")} submittedRows={submittedRows} incomplete={incomplete} onChange={setDashboards}
          onRowsChanged={() => { if (placed.on("dashboards")) update.reset(); }} />
        <ErrorText message={placed.general}
          onRetry={error && retryable && failedPatch ? () => update.mutate(failedPatch) : undefined} />
        <div><button className="desk-button-primary" type="submit" disabled={update.isPending}>{t`Save Grafana connection`}</button></div>
      </form>
      <GrafanaTokenCard scope={scope} connection={data} />
      <GrafanaToolsCard scope={scope} connection={data} />
      <p className="text-sm text-muted">
        {scope.kind === "platform"
          ? t`Grafana reads the platform views in schema ${ph({ schema: data.database.schema })} with the platform login.`
          : t`Grafana reads only this space's views in schema ${ph({ schema: data.database.schema })}, with this space's read-only login.`}
      </p>
    </section>
  );
}
