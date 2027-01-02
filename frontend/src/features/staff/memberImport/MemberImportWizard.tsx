import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { FlowLayout } from "../../../components/layouts/FlowLayout";
import { importFileError } from "../panels/BulkImportHelpers";
import { ScreenHelp } from "../../help/HelpLink";
import {
  lifecycleApi, lifecycleKeys, toCsv, type ImportPreview, type ImportResult,
} from "../membershipLifecycleApi";
import { ImportFilePicker, ImportIntro, ImportMapping, ImportPreviewTable } from "./ImportSteps";
import { SheetLinkField, SourcePicker, sheetLinkProblem, type ImportSource } from "./SheetSource";
import { ImportUnitFields, appendImportUnit, type ImportUnitChoice } from "../units/ImportUnitFields";

// Built when shown (not at import), so the column names follow the active language.
const fields = (): [string, string][] => [
  ["email", t`Email (required)`], ["name", t`Name`], ["phone", t`Phone`], ["member_number", t`Member number used before`],
  ["plan", t`Plan (name)`], ["starts_on", t`Term start`], ["ends_on", t`Term end`], ["state_code", t`State code`],
  ["gstin", t`GSTIN`], ["notes", t`Staff notes`], ["record_only", t`Record only (yes/no)`],
];
type Step = "upload" | "preview" | "result";

type Input = { source: ImportSource; file: File | null; url: string; sheetSha?: string };

function form(input: Input, mapping: Record<string, string>, recordOnly: number[], skip: number[]) {
  const body = new FormData();
  if (input.source === "google_sheet") {
    body.append("source", "google_sheet");
    body.append("url", input.url.trim());
    if (input.sheetSha) body.append("sheet_sha256", input.sheetSha);
  } else body.append("file", input.file as File);
  body.append("mapping", JSON.stringify(Object.fromEntries(Object.entries(mapping).filter(([, column]) => column))));
  body.append("record_only_rows", JSON.stringify(recordOnly));
  body.append("skip_rows", JSON.stringify(skip));
  return body;
}

/** Map → preview (a dry run) → result, with the result downloadable as CSV (G18, #128 C-13).
 * With `sheetsEnabled` (`membership.import_sheets`, L13) the rows may come from a public Google Sheet.
 * With `unitsEnabled` (`membership.units`, parity O-B1) the rows may land in one unit, optionally held for its lead. */
export function MemberImportWizard({ makerspaceId, open, onClose, sheetsEnabled = false, unitsEnabled = false }: {
  makerspaceId: number; open: boolean; onClose: () => void; sheetsEnabled?: boolean; unitsEnabled?: boolean;
}) {
  const client = useQueryClient();
  const [step, setStep] = useState<Step>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<ImportSource>("file");
  const [url, setUrl] = useState("");
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [mappingChanged, setMappingChanged] = useState(false);
  const [recordOnly, setRecordOnly] = useState<number[]>([]);
  const [skip, setSkip] = useState<number[]>([]);
  const [unit, setUnit] = useState<ImportUnitChoice>({ unitId: null, verify: false });
  const preview = useMutation({
    mutationFn: () => lifecycleApi.importStep(makerspaceId, "preview",
      appendImportUnit(form({ source, file, url }, mapping, [], []), unitsEnabled ? unit : { unitId: null, verify: false })) as Promise<ImportPreview>,
    onSuccess: (data) => { setMapping(data.mapping); setMappingChanged(false); setStep("preview"); },
  });
  const apply = useMutation({
    mutationFn: () => lifecycleApi.importStep(makerspaceId, "apply",
      appendImportUnit(form({ source, file, url, sheetSha: preview.data?.sheet_sha256 }, mapping, recordOnly, skip), unitsEnabled ? unit : { unitId: null, verify: false })) as Promise<ImportResult>,
    // UX-B: imported members join the register and the roster, so both refresh with the imported list.
    onSuccess: () => { setStep("result"); for (const queryKey of [lifecycleKeys.imported(makerspaceId), ["membership-l4", makerspaceId, "register"], ["members", makerspaceId]]) void client.invalidateQueries({ queryKey }); },
  });
  const reset = () => { setStep("upload"); setFile(null); setUrl(""); setSource("file"); setMapping({}); setRecordOnly([]); setSkip([]); setUnit({ unitId: null, verify: false }); preview.reset(); apply.reset(); onClose(); };
  const fresh = () => { setMapping({}); preview.reset(); apply.reset(); };
  const sheet = sheetsEnabled && source === "google_sheet";
  const result = apply.data;
  const download = () => {
    if (!result) return;
    const blob = new Blob([toCsv(result.rows, ["row", "email", "action", "status", "reason"])], { type: "text/csv" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `member-import-${result.batch_id}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  const steps = (["upload", "preview", "result"] as Step[]).map((key, index, all) => ({
    key, label: { upload: t`Choose and map`, preview: t`Preview`, result: t`Result` }[key],
    state: (key === step ? "current" : all.indexOf(step) > index ? "done" : "todo") as "done" | "current" | "todo",
  }));
  const failure = preview.error ?? apply.error;
  return <FlowLayout presentation="dialog" open={open} title={t`Import members`}
    subject={sheetsEnabled ? t`CSV, Excel or a public Google Sheet, read on the server. Nobody is linked until they accept.` : t`CSV or Excel, read on the server. Nobody is linked until they accept.`}
    steps={steps} current={step} onCancel={reset} state={{ status: "ready" }}
    leaveGuard={step === "preview" ? t`Leave without importing? Nothing has been saved yet.` : undefined}
    error={failure ? { size: "inline", tone: "danger", lead: t`Import problem`, body: importFileError(failure) } : undefined}
    result={step === "result" && result ? { tone: "success", title: t`Import finished`,
      summary: <>{t`Invited ${ph({ invited: result.counts.invited ?? 0 })}, record only ${ph({ recordOnly: result.counts.record_only ?? 0 })}, updated ${ph({ updated: result.counts.updated ?? 0 })}, skipped ${ph({ skipped: result.counts.skipped ?? 0 })}.`}</>,
      next: { label: t`Done`, onClick: reset }, undo: { label: t`Download result CSV`, onClick: download } } : undefined}
    footer={step === "upload" ? { next: { label: t`Preview`, pending: preview.isPending, disabled: sheet ? Boolean(sheetLinkProblem(url)) : !file,
      disabledReason: sheet ? t`Paste a Google Sheets link first.` : t`Choose a file first.`, onClick: () => preview.mutate() } }
      : { back: { label: t`Back`, onClick: () => setStep("upload") },
        next: { label: t`Import`, pending: apply.isPending, disabled: mappingChanged || preview.isPending || (!preview.data?.counts.create && !preview.data?.counts.update),
          disabledReason: mappingChanged ? t`Check the new column mapping before importing.` : t`Nothing to import.`, onClick: () => { if (!mappingChanged && !preview.isPending) apply.mutate(); } } }}
    work={step === "upload" ? <div className="grid gap-4">
      <ScreenHelp screen="members.import" />
      <ImportIntro />
      {sheetsEnabled ? <SourcePicker value={source} onChange={(next) => { setSource(next); fresh(); }} /> : null}
      {sheet ? <SheetLinkField url={url} onUrl={(next) => { setUrl(next); fresh(); }} />
        : <ImportFilePicker file={file} onFile={(next) => { setFile(next); fresh(); }} />}
      {unitsEnabled ? <ImportUnitFields makerspaceId={makerspaceId} value={unit} onChange={setUnit} /> : null}
    </div>
      : <div className="grid gap-5">
        <ImportMapping fields={fields()} headers={preview.data?.headers ?? []} mapping={mapping} onMapping={next => { setMapping(next); setMappingChanged(true); setRecordOnly([]); setSkip([]); }}
          pending={preview.isPending} onRefresh={() => preview.mutate()} />
        <ImportPreviewTable preview={mappingChanged ? undefined : preview.data} recordOnly={recordOnly} skip={skip} onRecordOnly={setRecordOnly} onSkip={setSkip} />
      </div>} />;
}
