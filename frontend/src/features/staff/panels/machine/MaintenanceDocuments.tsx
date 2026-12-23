import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import { ConfirmDialog } from "../../../../components/ui";
import {
  uploadToContract,
  useDeleteMaintenanceDocument,
  useFinalizeMaintenanceDocument,
  useMaintenanceDocumentUrl,
  usePresignMaintenanceDocument,
  type MaintenanceDocument,
  type MaintenanceDocumentUpload,
} from "./maintenanceApi";

export function MaintenanceDocuments({
  machineId, logId, documents, canDelete, retired,
}: {
  machineId: number;
  logId: number;
  documents: MaintenanceDocument[];
  canDelete: boolean;
  retired: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [pendingUpload, setPendingUpload] = useState<MaintenanceDocumentUpload | null>(null);
  const [uploadError, setUploadError] = useState<Error | null>(null);
  const [deleteDocumentId, setDeleteDocumentId] = useState<number | null>(null);
  const presign = usePresignMaintenanceDocument(logId);
  const finalize = useFinalizeMaintenanceDocument(machineId, logId);
  const view = useMaintenanceDocumentUrl();
  const remove = useDeleteMaintenanceDocument(machineId, logId);

  const finish = async (upload: MaintenanceDocumentUpload) => {
    await finalize.mutateAsync(upload);
    setPendingUpload(null);
    setFile(null);
    if (input.current) input.current.value = "";
  };
  const upload = async () => {
    if (!file || uploading || finalize.isPending) return;
    setUploading(true);
    setUploadError(null);
    try {
      const contract = await presign.mutateAsync(file);
      await uploadToContract(file, contract);
      const uploaded = { object_key: contract.object_key, original_filename: file.name };
      setPendingUpload(uploaded);
      await finish(uploaded);
    } catch (caught) {
      setUploadError(caught instanceof Error ? caught : new Error(t`Unable to upload document.`));
    } finally {
      setUploading(false);
    }
  };
  const retryFinalize = async () => {
    if (!pendingUpload || uploading || finalize.isPending) return;
    setUploadError(null);
    try {
      await finish(pendingUpload);
    } catch (caught) {
      setUploadError(caught instanceof Error ? caught : new Error(t`Unable to finalize document.`));
    }
  };
  const error = uploadError ?? presign.error ?? finalize.error ?? view.error ?? remove.error;

  return (
    <div className="mt-3 grid gap-2 border-t border-line pt-3">
      <h4 className="title-section">{t`Attachments`}</h4>
      {documents.map((document) => (
        <div key={document.id} className="flex flex-wrap items-center gap-2 text-xs">
          <span className="min-w-0 flex-1 break-words text-muted">
            {document.original_filename ? <>{document.original_filename} · {formatBytes(document.size_bytes)}</>
              : t`Attachment #${ph({ documentId: document.id })} · ${ph({ sizeBytes: formatBytes(document.size_bytes) })}`}
          </span>
          <button className="desk-button-ghost" type="button" disabled={view.isPending} onClick={() => view.mutate({ id: document.id, tab: window.open("", "_blank") })}>
            {t`Download`}</button>
          {canDelete && !retired ? (
            <button
              className="desk-button-danger"
              type="button"
              onClick={() => setDeleteDocumentId(document.id)}
            >
              {t`Delete`}</button>
          ) : null}
        </div>
      ))}
      {!documents.length ? <span className="text-xs text-muted">{t`No attachments.`}</span> : null}
      {!retired ? (
        <div className="flex flex-wrap items-end gap-2">
          <label className="eyebrow grid min-w-0 flex-1 gap-1">
            {t`Add supporting document`}<input
              ref={input}
              className="desk-input"
              type="file"
              disabled={uploading || finalize.isPending}
              accept=".pdf,.jpg,.jpeg,.png,.webp,.stl,.3mf,.step,.stp,.obj,.amf,.ply,.gcode,.gco,.iges,.igs,.dxf"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setUploadError(null);
              }}
            />
          </label>
          <button
            className="desk-button-primary"
            type="button"
            disabled={!file || uploading || finalize.isPending}
            onClick={() => void upload()}
          >
            {uploading || finalize.isPending ? t`Uploading...` : t`Upload`}
          </button>
          {pendingUpload && finalize.isError ? (
            <button className="desk-button-primary" type="button" disabled={uploading} onClick={() => void retryFinalize()}>
              {t`Retry finalize`}</button>
          ) : null}
        </div>
      ) : null}
      {error instanceof Error ? (
        <p className="text-sm text-danger" role="alert">{error.message}</p>
      ) : null}
      <ConfirmDialog
        open={deleteDocumentId !== null}
        title={t`Delete maintenance attachment?`}
        message={t`Permanently delete this maintenance attachment?`}
        confirmLabel={t`Delete attachment`}
        tone="danger"
        pending={remove.isPending} error={remove.error}
        onConfirm={() => {
          if (deleteDocumentId !== null) {
            remove.mutate(deleteDocumentId, { onSuccess: () => setDeleteDocumentId(null) });
          }
        }}
        onCancel={() => setDeleteDocumentId(null)}
      />
    </div>
  );
}

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}
