import { ph, t } from "@lingui/core/macro";
import { EmptyState } from "../../../components/ui/EmptyState";
import { ConfirmDialog, OverflowMenu, RelativeTime } from "../../../components/ui";
import { useId, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { requireUrl, safeStorageUrl } from "../../../lib/urlSafety";
import { uploadToStorage } from "../../../lib/storageUpload";

export type ToBuyReceipt = {
  id: number;
  created_at: string;
  uploaded_by: number | null;
  uploaded_by_username: string | null;
};

type UploadResponse = {
  object_key: string;
  upload: {
    url: string;
    fields?: Record<string, string>;
    method?: string;
    headers?: Record<string, string>;
  };
};

const MIME_BY_EXTENSION = new Map([
  ["pdf", "application/pdf"], ["jpg", "image/jpeg"], ["jpeg", "image/jpeg"], ["jpe", "image/jpeg"], ["jfif", "image/jpeg"],
  ["png", "image/png"], ["webp", "image/webp"],
]);
const MIME_ALIASES = new Map([["image/jpg", "image/jpeg"], ["image/pjpeg", "image/jpeg"], ["image/x-png", "image/png"], ["application/x-pdf", "application/pdf"]]);
const acceptedReceiptTypes = [...new Set(MIME_BY_EXTENSION.values()), ...Array.from(MIME_BY_EXTENSION.keys(), ext => `.${ext}`)].join(",");

export function ProcurementReceipts({ itemId, receipts, onChanged, canDelete = true }: {
  itemId: number; receipts: ToBuyReceipt[]; onChanged: () => void; canDelete?: boolean;
}) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [error, setError] = useState("");
  const [deleteId, setDeleteId] = useState<number | null>(null);

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const attached: string[] = [];
      for (const file of files) {
        try {
          await uploadReceipt(itemId, file);
          attached.push(file.name);
        } catch (error) {
          const detail = error instanceof Error ? error.message : t`Upload failed.`;
          const completed = attached.length ? t`Already attached: ${ph({ attached: attached.join(", ") })}. Choose only the remaining files to retry.` : "";
          throw new Error(t`Could not upload ${ph({ fileName: file.name })}. ${detail}` + (completed ? ` ${completed}` : ""));
        }
      }
    },
    onMutate: () => setError(""),
    onSettled: () => {
      if (inputRef.current) inputRef.current.value = "";
      onChanged();
    },
    onError: (err) => setError(err instanceof Error ? err.message : t`Upload failed.`),
  });

  const remove = useMutation({
    mutationFn: (receiptId: number) => staffRequest<void>(`/procurement/to-buy/receipts/${receiptId}`, { method: "DELETE" }),
    onSuccess: () => { setDeleteId(null); onChanged(); },
    onError: (err) => setError(err instanceof Error ? err.message : t`Could not delete receipt.`),
  });

  async function openReceipt(receiptId: number) {
    setError("");
    // r2 F6: the tab is opened inside the click, before any await, or phone browsers block it silently.
    const tab = window.open("", "_blank");
    if (!tab) { setError(t`The receipt could not open in a new tab. Allow pop-ups for this site and try again.`); return; }
    tab.opener = null;
    try {
      const { url } = await staffRequest<{ url: string }>(`/procurement/to-buy/receipts/${receiptId}/url`);
      tab.location.href = requireUrl(safeStorageUrl(url), t`The download address is invalid.`);
    } catch (err) {
      tab.close();
      setError(err instanceof Error ? err.message : t`Could not open receipt.`);
    }
  }

  return (
    <div className="min-w-0 space-y-4">
      <div className="grid gap-1">
        {receipts.length ? receipts.map((receipt) => (
          <div key={receipt.id} className="flex min-w-0 flex-wrap items-center gap-2 rounded-md border border-line bg-surface px-2 py-1 text-xs">
            <span className="min-w-0 flex-1 tabular-nums text-muted"><RelativeTime date={receipt.created_at} exact /></span>
            <button type="button" className="desk-button-ghost text-xs" onClick={() => openReceipt(receipt.id)}>{t`View`}</button>
            {canDelete ? <OverflowMenu label={t`Receipt actions`} actions={[{ label: t`Delete receipt`, confirms: true, tone: "danger", disabled: remove.isPending, onClick: () => setDeleteId(receipt.id) }]} /> : null}
          </div>
        )) : <EmptyState message={t`No receipts.`} />}
      </div>
      <label htmlFor={inputId} className="sr-only">{t`Add receipt`}</label>
      <input
        id={inputId}
        ref={inputRef}
        type="file"
        multiple
        accept={acceptedReceiptTypes}
        disabled={upload.isPending}
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          if (files.length) upload.mutate(files);
        }}
        className="block min-h-11 w-full max-w-full min-w-0 text-xs text-muted file:mr-2 file:rounded-lg file:border file:border-line file:bg-accent file:px-2 file:py-1 file:text-xs file:font-semibold file:text-on-accent"
      />
      {upload.isPending ? <p className="text-xs text-muted">{t`Uploading…`}</p> : null}
      {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
      <ConfirmDialog open={canDelete && deleteId !== null} title={t`Delete receipt?`} message={t`This file will no longer be attached to the purchase.`} confirmLabel={t`Delete`} tone="danger" pending={remove.isPending} error={remove.error} onCancel={() => setDeleteId(null)} onConfirm={() => { if (canDelete && deleteId !== null) remove.mutate(deleteId); }} />
    </div>
  );
}

async function uploadReceipt(itemId: number, file: File) {
  const extension = file.name.match(/\.([^.]+)$/)?.[1].toLowerCase() ?? "";
  const contentType = file.type && file.type !== "application/octet-stream" ? MIME_ALIASES.get(file.type) ?? file.type
    : MIME_BY_EXTENSION.get(extension) ?? "application/octet-stream";
  const uploadFile = file.type === contentType ? file : file.slice(0, file.size, contentType);
  const presigned = await staffRequest<UploadResponse>(`/procurement/to-buy/${itemId}/receipts/presign`, {
    method: "POST",
    body: JSON.stringify({
      filename: file.name,
      size: file.size,
      content_type: contentType,
    }),
  });

  if (presigned.upload.method === "PUT") {
    const response = await uploadToStorage(presigned.upload.url, {
      method: "PUT",
      body: uploadFile,
      headers: presigned.upload.headers,
    });
    if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
  } else {
    const formData = new FormData();
    Object.entries(presigned.upload.fields ?? {}).forEach(([key, value]) => formData.append(key, value));
    formData.append("file", uploadFile, file.name);
    const response = await uploadToStorage(presigned.upload.url, { method: "POST", body: formData });
    if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
  }

  return staffRequest(`/procurement/to-buy/${itemId}/receipts`, {
    method: "POST",
    body: JSON.stringify({ object_key: presigned.object_key }),
  });
}
