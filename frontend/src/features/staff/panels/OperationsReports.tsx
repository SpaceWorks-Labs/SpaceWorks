import { ph, t } from "@lingui/core/macro";
import { ReportAreaSections } from "./ReportAreaSections";
import { ReportSelectionProvider } from "./OperationsReportSelection";
import { useMemo, useEffect, useState } from "react";

import { OperationsReportExports, useOperationsReportExport } from "./OperationsReportExports";
import { Field, SegmentedControl } from "../../../components/ui";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";
import { DetailLayout } from "../../../components/layouts";
import { OperationsReportNavigation, OperationsReportPicker } from "./OperationsReportNavigation";
import { ReportSchedules } from "./ReportSchedules";
import { exportFormats } from "./operationsReportsConfig";
import type { ReportExportFormat } from "./ReportExportDialog";
import { type Makerspace, useStaffGet } from "./shared";
import { type ReportCatalog, type ReportKey } from "./operationsReportsConfig";
import { ServerReportViews } from "./ServerReportViews";
import { ReportHubFilters } from "./ReportHubFilters";
import { filterReports } from "./reportGroups";
import { usePinnedReports } from "./usePinnedReports";
import { presetRange } from "./reportPeriods";
import type { ReportViewState } from "./reportViewsApi";
import { PAYMENT_STATUSES, PAYMENT_SUBJECTS } from "../paymentsApi";
import { isRetryable } from "../../../lib/api/errors";

export function OperationsReports({
  makerspace,
  isSuperadmin,
  canViewAudit,
  canManageMachines,
  canViewFinance = false,
}: {
  makerspace: Makerspace;
  makerspaces: Makerspace[];
  isSuperadmin: boolean;
  printingOnly?: boolean;
  canViewAudit: boolean;
  canManageMachines: boolean;
  canViewFinance?: boolean;
}) {
  const [rangePreset, setRangePreset] = useState("custom");
  const [schedulesOpen, setSchedulesOpen] = useState(false);
  const [exportsOpen, setExportsOpen] = useState(false);
  const [allMakerspaces, setAllMakerspaces] = useState(() => isSuperadmin && new URLSearchParams(window.location.search).get("scope") === "all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [grain, setGrain] = useState("day");
  const [selectedReport, setSelectedReport] = useState<ReportKey>(() => new URLSearchParams(window.location.search).get("report") || "summary");
  const [columns, setColumns] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  // `?group=<module group>` is how the "Reports" link inside a module area lands on that module's reports.
  const [group, setGroup] = useState(() => new URLSearchParams(window.location.search).get("group") ?? "");
  // line-web-04b r6: the reports use the last clear number; text that is no number is refused beside the box, never read as "blank".
  const [months, setMonths] = useState("");
  const [monthsText, setMonthsText] = useState("");
  const monthsProblem = monthsText ? parseIntegerDraft(monthsText, 1, 120).error : null;
  const typeMonths = (text: string) => { setMonthsText(text); if (!text || !parseIntegerDraft(text, 1, 120).error) setMonths(text); };
  const [paymentStatus, setPaymentStatus] = useState("");
  const [paymentSubject, setPaymentSubject] = useState("");
  const aggregate = isSuperadmin && allMakerspaces;
  const scopeKey = aggregate ? "all" : makerspace.id;
  const { pinned, toggle: togglePin } = usePinnedReports(scopeKey);
  const analyticsBase = aggregate ? "/admin/analytics" : `/admin/makerspace/${makerspace.id}/analytics`;
  const reportsBase = aggregate ? "/admin/reports" : `/admin/makerspace/${makerspace.id}/reports`;
  const dateQuery = [startDate ? `start=${encodeURIComponent(startDate)}` : "", endDate ? `end=${encodeURIComponent(endDate)}` : ""].filter(Boolean).join("&");
  const dateSuffix = dateQuery ? `&${dateQuery}` : "";
  const reportsEnabled = aggregate || (makerspace.enabled_modules ?? []).includes("reports");
  const catalog = useStaffGet<ReportCatalog>(
    ["report-catalog", scopeKey],
    aggregate ? "/admin/reports/catalog" : `/admin/makerspace/${makerspace.id}/reports/catalog`,
    reportsEnabled,
  );
  // Off-source reports are hidden, not disabled (#183B); the server already drops them.
  const catalogEntries = useMemo(
    () => (reportsEnabled && !catalog.isError ? (catalog.data?.results ?? []).filter(item => item.available !== false) : []),
    [reportsEnabled, catalog.isError, catalog.data],
  );
  useEffect(() => {
    if (!selectedReport || !catalog.data || catalogEntries.some((item) => item.key === selectedReport && item.available !== false)) return;
    const firstAvailable = catalogEntries.find((item) => item.available !== false);
    if (firstAvailable) setSelectedReport(firstAvailable.key);
  }, [catalog.data, catalogEntries, selectedReport]);
  const shownReports = useMemo(() => filterReports(catalogEntries, query, group), [catalogEntries, query, group]);
  const hardwareEnabled = canViewAudit && reportsEnabled;


  const scopeLabel = aggregate ? t`all makerspaces` : makerspace.name;
  const availableExports = reportsEnabled ? catalogEntries.filter((report) => report.exportable && report.available !== false) : [];
  const selected = catalogEntries.find((report) => report.key === selectedReport);
  const grainLabels: Record<string, string> = { day: t`Day`, week: t`Week`, month: t`Month` };
  const effectiveGrain = (selected?.grains ?? ["day"]).includes(grain) ? grain : selected?.grains[0] ?? "day";
  const savedState: ReportViewState = {
    report_key: selectedReport, grain: effectiveGrain, columns,
    filters: { ...(startDate ? { start: startDate } : {}), ...(endDate ? { end: endDate } : {}),
      ...(months && selectedReport === "member-retention" ? { months: Number(months) } : {}),
      ...(selectedReport === "payment-reconciliation" && paymentStatus ? { status: paymentStatus } : {}),
      ...(selectedReport === "payment-reconciliation" && paymentSubject ? { subject_type: paymentSubject } : {}) },
  };
  const applyView = (state: ReportViewState) => {
    setRangePreset("custom");
    setStartDate(state.filters.start ?? ""); setEndDate(state.filters.end ?? "");
    setSelectedReport(state.report_key); setGrain(state.grain); setColumns(state.columns);
    typeMonths(state.filters.months ? String(state.filters.months) : "");
    setPaymentStatus(state.filters.status ?? ""); setPaymentSubject(state.filters.subject_type ?? "");
  };

  const exportReport = useOperationsReportExport({ reports: availableExports, grain: effectiveGrain,
    filters: { months, status: paymentStatus, subject_type: paymentSubject }, reportsBase, dateSuffix, aggregate });
  const formats = selected ? exportFormats(selected) : [];
  const exportSelected = (format: ReportExportFormat) => exportReport.mutate({ report: selectedReport, format });
  const canExport = formats.length > 0 && availableExports.some(report => report.key === selectedReport);
  const setPreset = (value: string) => {
    setRangePreset(value);
    if (value === "custom") return;
    const { start, end } = presetRange(value, makerspace.timezone || "UTC");
    setStartDate(start); setEndDate(end);
  };
  const selectReport = (key: string) => { setSelectedReport(key); setColumns([]); };

  return <>
    <DetailLayout title={t`Reports`} width="wide" asideSide="start"
      meta={[t`Operations reporting for ${scopeLabel}.`, selected?.title ?? t`Choose a report`]}
      state={{ status: catalog.isLoading ? "loading" : catalog.isError ? "error" : "ready",
        error: isRetryable(catalog.error) ? (t`Couldn't load reports. Try again.`) : (catalog.error instanceof Error ? catalog.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(catalog.error) ? () => void catalog.refetch() : undefined }}
      isEmpty={reportsEnabled && catalog.isSuccess && !catalogEntries.length}
      empty={{ message: t`No report is available to your role here. Reports appear when your role holds the action a report needs and its module is on.` }}
      actions={{ primary: { label: t`Export`, pending: exportReport.isPending, pendingLabel: t`Exporting…`,
        disabled: !canExport, disabledReason: !canExport ? t`Choose an available exportable report.` : undefined, onClick: () => exportSelected(formats[0] ?? "csv") },
        secondary: !aggregate && reportsEnabled ? { label: t`Schedule…`, onClick: () => setSchedulesOpen(true) } : undefined,
        overflow: [...(canExport ? formats.map(format => ({ label: t`Export ${ph({ format: format.toUpperCase() })}`, onClick: () => exportSelected(format) })) : []),
          ...(availableExports.length ? [{ label: t`Export any report`, confirms: true, onClick: () => setExportsOpen(true) }] : [])] }}
      aside={<OperationsReportNavigation reports={shownReports} selected={selectedReport} onSelect={selectReport} pinned={pinned} onTogglePin={togglePin} />}
      main={<ReportSelectionProvider selected={selectedReport} columns={columns} grain={effectiveGrain} catalog={catalogEntries}
        hardware={hardwareEnabled} finance={canViewFinance || isSuperadmin} machines={canManageMachines}>
      <div className="space-y-6">
      <section aria-label={t`Report configuration`} className="rounded-xl border border-line bg-panel p-5">
        <ReportHubFilters reports={catalogEntries} visibleCount={shownReports.length} reportsEnabled={reportsEnabled} loading={catalog.isLoading || catalog.isError}
          query={query} group={group} onQuery={setQuery} onGroup={setGroup} />
        <OperationsReportPicker reports={shownReports} selected={selectedReport} onSelect={selectReport} pinned={pinned} />
        <div className="mb-5"><SegmentedControl label={t`Date range`} value={rangePreset} onChange={setPreset}
          options={[{ value: "7", label: t`7 days` }, { value: "30", label: t`30 days` }, { value: "90", label: t`90 days` }, { value: "month", label: t`This month` }, { value: "last_month", label: t`Last month` }, { value: "custom", label: t`Custom` }]} /></div>

        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0 flex-1 basis-64">
            <h3 className="title-section">
              {t`Operations reporting for ${scopeLabel}`}
            </h3>
            <p className="text-xs text-muted">
              {t`Reports available for your actions and enabled modules.`}</p>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="eyebrow grid gap-1">
              <span>{t`Start`}</span>
              <input className="desk-input" type="date" value={startDate} onChange={(event) => { setRangePreset("custom"); setStartDate(event.target.value); }} />
            </label>
            <label className="eyebrow grid gap-1">
              <span>{t`End`}</span>
              <input className="desk-input" type="date" value={endDate} onChange={(event) => { setRangePreset("custom"); setEndDate(event.target.value); }} />
            </label>
            {selected?.grains.length ? <label className="eyebrow grid gap-1">
              <span>{t`Group by`}</span>
              <select className="desk-input max-w-full" value={effectiveGrain} onChange={(event) => setGrain(event.target.value)}>
                {(selected?.grains ?? ["day"]).map((value) => <option key={value} value={value}>{grainLabels[value]}</option>)}
              </select>
            </label> : null}
            {isSuperadmin ? (
              <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-current"
                  checked={allMakerspaces}
                  onChange={(event) => setAllMakerspaces(event.target.checked)}
                />
                {t`All makerspaces`}</label>
            ) : null}
          </div>
        </div>
        {catalog.error ? <div role="alert" className="mt-3 flex flex-wrap items-center gap-3 text-sm text-danger">
          <p>{isRetryable(catalog.error) ? t`Couldn't load reports. Try again.${ph({ error: catalog.error instanceof Error && catalog.error.message ? ` ${catalog.error.message}` : "" })}` : (catalog.error instanceof Error ? catalog.error.message : t`This content is no longer available for your access.`)}</p>
          {isRetryable(catalog.error) ? <button type="button" className="desk-button" onClick={() => void catalog.refetch()}>{t`Retry`}</button> : null}
        </div> : null}
        {selectedReport === "member-retention" ? <div className="mt-3"><Field label={t`Retention months (blank: 3, 6, 12)`} error={monthsProblem ?? undefined}><input className="desk-input" type="number" min={1} max={120} value={shownBoxText(monthsText)} onChange={(event) => typeMonths(boxText(event.target))} /></Field></div> : null}
        {selectedReport === "payment-reconciliation" ? <div className="flex flex-wrap gap-2 mt-3">
          <label className="eyebrow grid gap-1">{t`Report payment status`}<select className="desk-input max-w-full" value={paymentStatus} onChange={(event) => setPaymentStatus(event.target.value)}><option value="">{t`All statuses`}</option>{PAYMENT_STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label className="eyebrow grid gap-1">{t`Report charge type`}<select className="desk-input max-w-full" value={paymentSubject} onChange={(event) => setPaymentSubject(event.target.value)}><option value="">{t`All types`}</option>{PAYMENT_SUBJECTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        </div> : null}
        {!aggregate && reportsEnabled && (makerspace.enabled_features ?? []).includes("reports.saved_views") ?
          <ServerReportViews key={makerspace.id} makerspaceId={makerspace.id} state={savedState} fields={selected?.fields ?? []} onColumns={setColumns} onApply={applyView} /> : null}
        {!reportsEnabled ? <p className="mt-3 text-sm text-muted">{t`Module disabled`}</p> : null}
      </section>

      {reportsEnabled ? <ReportAreaSections reports={shownReports} selected={selectedReport} onSelect={selectReport} pinned={pinned} onTogglePin={togglePin}
        base={analyticsBase} period={{ start: startDate, end: endDate, grain: effectiveGrain }} makerspaceId={aggregate ? undefined : makerspace.id}
        filters={{ ...(selectedReport === "member-retention" && months ? { months } : {}),
          ...(selectedReport === "payment-reconciliation" ? { status: paymentStatus, subject_type: paymentSubject } : {}) }} /> : null}
      {exportReport.error ? <p role="alert" className="text-sm text-danger">{t`Couldn't export this report: ${ph({ errorMessage: exportReport.error.message })}`}</p> : null}
    {exportReport.dialog}
    {availableExports.length ? <DetailLayout presentation="drawer" open={exportsOpen} onClose={() => setExportsOpen(false)}
      title={t`Export reports`} state={{ status: "ready" }} main={<OperationsReportExports reports={availableExports} selectedReport={selectedReport}
        onSelect={selectReport} reportsBase={reportsBase} dateSuffix={dateSuffix} grain={effectiveGrain} aggregate={aggregate}
        filters={{ months, status: paymentStatus, subject_type: paymentSubject }} />} /> : null}
    {!aggregate && reportsEnabled ? <DetailLayout presentation="drawer" open={schedulesOpen} onClose={() => setSchedulesOpen(false)}
      title={t`Scheduled reports`} state={{ status: "ready" }} main={<ReportSchedules makerspaceId={makerspace.id}
        reports={availableExports.filter(report => report.schedulable !== false)} />} /> : null}
    </div></ReportSelectionProvider>} />

  </>;
}
