import { ph, t } from "@lingui/core/macro";
import { useId } from "react";

import { ErrorText } from "../../../components/ui";
import { placeFieldErrors, StructuredApiError } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import type { GrafanaDashboardEntry } from "./grafanaApi";

const blank = (): GrafanaDashboardEntry => ({ uid: "", title: "", mode: "public", public_token: "" });

/** A row somebody started without its UID; an untouched row may still be dropped on save. */
export const lacksUid = (row: GrafanaDashboardEntry) =>
  !row.uid.trim() && Boolean(row.title.trim() || (row.mode === "public" && row.public_token.trim()));

/** The Grafana dashboards to list in the console: uid, title, how to show it, and the
 *  public dashboard access token when shown as a public dashboard. */
export function GrafanaDashboardsEditor({ rows, disabled, error, message, submittedRows, incomplete = false, onChange, onRowsChanged }: {
  rows: GrafanaDashboardEntry[];
  disabled: boolean;
  error: unknown;
  message?: string;
  submittedRows: readonly number[];
  /** The last save was stopped because a row has no UID. */
  incomplete?: boolean;
  onChange: (rows: GrafanaDashboardEntry[]) => void;
  onRowsChanged: () => void;
}) {
  const errorIds = useId();
  // DRF may refuse the entire list, or return a validation dictionary per submitted row.
  const rowErrors: readonly unknown[] = Array.isArray(error) ? error : [];
  const isRowError = (value: unknown): value is Record<string, unknown> =>
    Boolean(value) && typeof value === "object" && !Array.isArray(value);
  const group = wireFieldErrors(() => rowErrors.some(isRowError) ? undefined : message, errorIds)("dashboards");
  const setRow = (index: number, change: Partial<GrafanaDashboardEntry>) =>
    onChange(rows.map((row, at) => (at === index ? { ...row, ...change } : row)));
  const replaceRows = (next: GrafanaDashboardEntry[]) => {
    onRowsChanged();
    onChange(next);
  };
  return (
    <fieldset className="grid gap-2" disabled={disabled} {...group.control}>
      <legend className="text-sm font-semibold text-ink">{t`Grafana dashboards to show`}</legend>
      <p className="text-sm text-muted">{t`The UID is the part after /d/ in the dashboard's address. Public shows a Grafana public dashboard; Image shows a picture Grafana renders.`}</p>
      {rows.map((row, index) => {
        const validation = rowErrors[submittedRows.indexOf(index)];
        const shown = row.mode === "public" ? ["uid", "title", "mode", "public_token"] : ["uid", "title", "mode"];
        const missingUid = incomplete && lacksUid(row);
        const errors = placeFieldErrors(isRowError(validation) && Object.keys(validation).length
          ? new StructuredApiError(400, validation) : null, shown);
        const wire = wireFieldErrors(field => missingUid && field === "uid" ? t`Enter this dashboard's UID, or remove the row.` : errors.on(field), `${errorIds}-${index}`);
        const uid = wire("uid");
        const title = wire("title");
        const mode = wire("mode");
        const token = wire("public_token");
        return (
          <div className="flex flex-wrap items-end gap-2" key={index}>
            <label className="grid gap-1 text-sm">{t`UID`}
              <input className="desk-input w-40" value={row.uid} maxLength={40} aria-label={t`Grafana dashboard ${ph({ number: index + 1 })} UID`}
                {...uid.control} onChange={(event) => setRow(index, { uid: event.target.value })} />
              {uid.message}
            </label>
            <label className="grid min-w-48 flex-1 gap-1 text-sm">{t`Title`}
              <input className="desk-input" value={row.title} maxLength={120} aria-label={t`Grafana dashboard ${ph({ number: index + 1 })} title`}
                {...title.control} onChange={(event) => setRow(index, { title: event.target.value })} />
              {title.message}
            </label>
            <label className="grid gap-1 text-sm">{t`Show as`}
              <select className="desk-input" value={row.mode} aria-label={t`Grafana dashboard ${ph({ number: index + 1 })} display`}
                {...mode.control} onChange={(event) => setRow(index, { mode: event.target.value === "render" ? "render" : "public" })}>
                <option value="public">{t`Public dashboard`}</option>
                <option value="render">{t`Image`}</option>
              </select>
              {mode.message}
            </label>
            {row.mode === "public" ? (
              <label className="grid min-w-48 flex-1 gap-1 text-sm">{t`Public access token`}
                <input className="desk-input" value={row.public_token} maxLength={64} autoComplete="off"
                  aria-label={t`Grafana dashboard ${ph({ number: index + 1 })} public access token`}
                  {...token.control} onChange={(event) => setRow(index, { public_token: event.target.value.trim() })} />
                {token.message}
              </label>
            ) : null}
            <button className="desk-button" type="button" onClick={() => replaceRows(rows.filter((_, at) => at !== index))}>{t`Remove`}</button>
            <ErrorText message={errors.general} />
          </div>
        );
      })}
      {group.message}
      <p className="text-sm text-muted">{t`The public access token is the last part of the link Grafana gives when you share a dashboard publicly.`}</p>
      <div><button className="desk-button" type="button" onClick={() => replaceRows([...rows, blank()])}>{t`Add Grafana dashboard`}</button></div>
    </fieldset>
  );
}
