import { useState } from "react";

import { ReportExportDialog, type ExportSelection, type ReportExportFormat } from "./ReportExportDialog";

export function useReportExportDialog(makerspaceId: number | undefined, platform = false) {
  const [selection, setSelection] = useState<ExportSelection | null>(null);
  const base = platform ? `/admin/platform/analytics/makerspaces/${makerspaceId}/reports/`
    : `/admin/makerspace/${makerspaceId}/reports/`;
  return {
    open(report: string, format: ReportExportFormat, title: string, filters?: URLSearchParams) {
      const params = new URLSearchParams(filters);
      params.set("format", format);
      setSelection({ path: `${base}${report}/export`, query: String(params), filename: `${report}.${format}`, title, format });
    },
    dialog: selection?.path.startsWith(base)
      ? <ReportExportDialog key={selection.path + selection.query} selection={selection} onClose={() => setSelection(null)} />
      : null,
  };
}
