import { t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { downloadStaffFile } from "../../../lib/api";
import { ErrorBlock } from "../../../components/ui";
import { ReportSchedules } from "./ReportSchedules";
import { exportFormats, reportGrain, type ReportCatalog, type ReportKey } from "./operationsReportsConfig";
import { ReportExportDialog, type ExportSelection, type ReportExportFormat } from "./ReportExportDialog";

type ReportEntry = ReportCatalog["results"][number] & { export_estimate?: boolean };
type ExportRequest = { report: string; format: ReportExportFormat };

export function useOperationsReportExport({ reports, grain, filters = {}, reportsBase, dateSuffix, aggregate }: {
  reports: ReportEntry[]; grain: string; filters?: { months?: string; status?: string; subject_type?: string };
  reportsBase: string; dateSuffix: string; aggregate: boolean;
}) {
  const [selection, setSelection] = useState<ExportSelection | null>(null);
  const download = useMutation({
    mutationFn: ({ path, query, filename }: ExportSelection) => downloadStaffFile(`${path}?${query}`, filename),
  });
  function mutate({ report, format }: ExportRequest) {
    const definition = reports.find(entry => entry.key === report);
    const exportGrain = reportGrain(definition, grain);
    const params = new URLSearchParams();
    if (report === "member-retention" && filters.months) params.set("months", filters.months);
    if (report === "payment-reconciliation") {
      if (filters.status) params.set("status", filters.status);
      if (filters.subject_type) params.set("subject_type", filters.subject_type);
    }
    const target = {
      path: `${reportsBase}/${report}/export`,
      query: `format=${format}${dateSuffix}&grain=${encodeURIComponent(exportGrain)}${params.size ? `&${params}` : ""}`,
      filename: `${aggregate ? "all-makerspaces-" : ""}${report}.${format}`,
      title: definition?.title ?? report,
      format,
    };
    if (definition?.export_estimate) setSelection(target);
    else download.mutate(target);
  }
  return {
    isPending: download.isPending,
    error: download.error,
    retry: () => { if (download.variables) download.mutate(download.variables); },
    mutate,
    dialog: selection?.path.startsWith(`${reportsBase}/`)
      ? <ReportExportDialog key={selection.path + selection.query} selection={selection} onClose={() => setSelection(null)} /> : null,
  };
}

// Every exportable report with a button per format, so any report can be exported without
// selecting it first. Opened from the Reports header; schedules have their own drawer.
// It owns the export mutation (a file download, not server state, so nothing is invalidated).
export function OperationsReportExports({
  reports,
  selectedReport,
  onSelect,
  reportsBase,
  dateSuffix,
  filters = {},
  grain,
  aggregate,
  makerspaceId,
  reportsEnabled = false,
}: {
  reports: ReportEntry[];
  selectedReport: ReportKey;
  onSelect: (key: ReportKey) => void;
  reportsBase: string;
  dateSuffix: string;
  filters?: { months?: string; status?: string; subject_type?: string };
  grain: string;
  aggregate: boolean;
  /** With a makerspace, schedules render under the grid (the Reports page keeps them in their own drawer). */
  makerspaceId?: number;
  reportsEnabled?: boolean;
}) {
  const exportReport = useOperationsReportExport({ reports, grain, filters, reportsBase, dateSuffix, aggregate });

  return (
    <section aria-label={t`Exports`}>
        <div className="grid gap-3 sm:grid-cols-2">
          {reports.map((definition) => (
            <div key={definition.key} className={`rounded-md border p-3 ${selectedReport === definition.key ? "border-accent bg-accent-soft" : "border-line bg-bg"}`}>
              <h3 className="title-section">{definition.title}</h3>
              <div className="mt-3 flex flex-wrap gap-2">
                {exportFormats(definition).map((format) => (
                  <button key={format} className="desk-button" type="button" disabled={exportReport.isPending} onClick={() => { onSelect(definition.key); exportReport.mutate({ report: definition.key, format }); }}>
                    {format.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        <ErrorBlock className="mt-3" error={exportReport.error}
          onRetry={exportReport.retry} />
        {exportReport.dialog}
      {/* Only schedulable definitions reach schedules: email/chat delivery of e.g. the
          audit trail would broaden custody of accountability data. */}
      {makerspaceId !== undefined && !aggregate && reportsEnabled ? (
        <ReportSchedules makerspaceId={makerspaceId} reports={reports.filter((report) => report.schedulable !== false)} />
      ) : null}
    </section>
  );
}
