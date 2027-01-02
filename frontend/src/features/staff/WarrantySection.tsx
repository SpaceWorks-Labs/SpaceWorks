import { ph, t } from "@lingui/core/macro";
import { ConfirmDialog, ErrorBlock, SettingsActions, SettingsRow } from "../../components/ui";
import { useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { WarrantyStatusBadge } from "./WarrantyStatusBadge";
import {
  deleteWarrantyDocument,
  getWarranty,
  getWarrantyDocumentUrl,
  saveWarranty,
  uploadWarrantyDocument,
  type Warranty,
  type WarrantyHostKind,
  type WarrantyPayload,
} from "./warrantyApi";
import { LogoLoader } from "../../components/LogoLoader";
import { changedOnly } from "../../lib/keepTyped";
import { useServerDraft } from "../../lib/useServerDraft";
import { isRetryable } from "../../lib/api/errors";
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";

type WarrantySectionProps = {
  hostKind: WarrantyHostKind;
  hostId: number;
  disabled?: boolean;
};

type WarrantyForm = {
  purchased_on: string;
  warranty_expires_on: string;
  vendor_name: string;
  vendor_contact: string;
};

const emptyForm: WarrantyForm = {
  purchased_on: "",
  warranty_expires_on: "",
  vendor_name: "",
  vendor_contact: "",
};

const acceptedDocumentTypes = "application/pdf,image/jpeg,image/png,image/webp";

export function WarrantySection({ hostKind, hostId, disabled = false }: WarrantySectionProps) {
  const queryClient = useQueryClient();
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const queryKey = ["warranty", hostKind, hostId] as const;
  const warranty = useQuery({
    queryKey,
    queryFn: () => getWarranty(hostKind, hostId),
  });
  // F23: typed details survive the refetch an upload or removal starts, and nothing can be typed before they load.
  const draft = useServerDraft(formFromWarranty(warranty.data ?? null));
  const { value: form, set: setForm } = draft;
  const locked = disabled || !warranty.isSuccess;
  const [documentError, setDocumentError] = useState("");
  const [deleteId, setDeleteId] = useState<number | null>(null);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey });
    queryClient.invalidateQueries({ queryKey: ["warranties"] });
  };

  const save = useMutation({
    mutationFn: () => saveWarranty(hostKind, hostId, changedOnly(payloadFromForm(form), payloadFromForm(draft.loaded))),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKey, updated);
      draft.reset();
      queryClient.invalidateQueries({ queryKey: ["warranties"] });
    },
  });

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      if (!warranty.data) throw new Error(t`Save warranty details first to attach documents.`);
      const attached: string[] = [];
      for (const file of files) {
        try {
          await uploadWarrantyDocument(warranty.data.id, file);
          attached.push(file.name);
        } catch (error) {
          const detail = error instanceof Error ? error.message : t`Upload failed.`;
          const completed = attached.length ? t`Already attached: ${ph({ attached: attached.join(", ") })}. Choose only the remaining files to retry.` : "";
          throw new Error(t`Could not upload ${ph({ fileName: file.name })}. ${detail}` + (completed ? ` ${completed}` : ""));
        }
      }
    },
    onMutate: () => setDocumentError(""),
    onSettled: () => {
      if (inputRef.current) inputRef.current.value = "";
      invalidate();
    },
    onError: (err) => setDocumentError(err instanceof Error ? err.message : t`Upload failed.`),
  });

  const remove = useMutation({
    mutationFn: deleteWarrantyDocument,
    onSuccess: () => { setDeleteId(null); invalidate(); },
  });

  const current = warranty.data;
  const documents = current?.documents ?? [];
  const typed = JSON.stringify(form) !== JSON.stringify(formFromWarranty(current ?? null));

  async function openDocument(documentId: number) {
    setDocumentError("");
    // r2 F6: the tab is opened inside the click, before any await, or phone browsers block it silently.
    const tab = window.open("", "_blank");
    if (!tab) { setDocumentError(t`The document could not open in a new tab. Allow pop-ups for this site and try again.`); return; }
    tab.opener = null;
    try {
      const { url } = await getWarrantyDocumentUrl(documentId);
      tab.location.href = requireUrl(safeStorageUrl(url), t`The download address is invalid.`);
    } catch (err) {
      tab.close();
      setDocumentError(err instanceof Error ? err.message : t`Could not open document.`);
    }
  }

  return (
    <section className="min-w-0 rounded-md border border-line bg-bg p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="title-section">{t`Warranty`}</h4>
        <WarrantyStatusBadge status={current?.status ?? "unknown"} />
      </div>

      {warranty.isLoading ? <LogoLoader size={48} className="min-h-40 py-3" /> : null}
      {warranty.error ? <ErrorBlock resource={t`warranty details`} error={warranty.error} onRetry={isRetryable(warranty.error) ? () => { void warranty.refetch(); } : undefined} /> : null}

      <div className="mt-3 divide-y divide-line">
        <WarrantyInput
          label={t`Purchased`}
          type="date"
          value={form.purchased_on}
          disabled={locked || save.isPending}
          onChange={(value) => setForm((currentForm) => ({ ...currentForm, purchased_on: value }))}
        />
        <WarrantyInput
          label={t`Expires`}
          type="date"
          value={form.warranty_expires_on}
          disabled={locked || save.isPending}
          onChange={(value) => setForm((currentForm) => ({ ...currentForm, warranty_expires_on: value }))}
        />
        <WarrantyInput
          label={t`Vendor`}
          value={form.vendor_name}
          disabled={locked || save.isPending}
          onChange={(value) => setForm((currentForm) => ({ ...currentForm, vendor_name: value }))}
        />
        <WarrantyInput
          label={t`Contact`}
          value={form.vendor_contact}
          disabled={locked || save.isPending}
          onChange={(value) => setForm((currentForm) => ({ ...currentForm, vendor_contact: value }))}
        />
      </div>

      {/* A first warranty may be saved empty, so documents can be attached to it; that alone is no typed text. */}
      {!locked && (!current || typed) ? <SettingsActions dirty={typed} pending={save.isPending}
        onDiscard={() => { draft.reset(); save.reset(); }} onSave={() => save.mutate()} /> : null}
      {save.error ? <ErrorBlock error={save.error} /> : null}

      <div className="mt-3 border-t border-line pt-3">
        <h5 className="title-section">{t`Documents`}</h5>
        {documents.length ? (
          <div className="mt-2 grid gap-2">
            {documents.map((document) => (
              <div key={document.id} className="flex min-w-0 flex-wrap items-center gap-2 rounded-md border border-line bg-surface px-2 py-1.5 text-xs">
                <span className="min-w-0 flex-1 break-words text-ink">{document.original_filename}</span>
                <span className="tabular-nums text-muted">{formatBytes(document.size_bytes)}</span>
                <button type="button" className="desk-button text-xs" onClick={() => openDocument(document.id)}>
                  {t`View`}</button>
                {!disabled ? (
                  <button
                    type="button"
                    className="desk-button-danger text-xs"
                    disabled={remove.isPending}
                    onClick={() => setDeleteId(document.id)}
                  >
                    {t`Remove…`}</button>
                ) : null}
              </div>
            ))}
          </div>
        ) : (
          <p className="mt-2 text-xs text-muted">{t`No documents attached.`}</p>
        )}

        {!disabled ? (
          current ? (
            <div className="mt-2">
              <label htmlFor={inputId} className="sr-only">{t`Add warranty documents`}</label>
              <input
                id={inputId}
                ref={inputRef}
                type="file"
                multiple
                accept={acceptedDocumentTypes}
                disabled={upload.isPending}
                onChange={(event) => {
                  const files = Array.from(event.target.files ?? []);
                  if (files.length) upload.mutate(files);
                }}
                className="block min-h-11 w-full max-w-full min-w-0 text-xs text-muted file:mr-3 file:rounded-lg file:border file:border-line file:bg-accent file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-on-accent"
              />
              {upload.isPending ? <p className="mt-1 text-xs text-muted">{t`Uploading…`}</p> : null}
            </div>
          ) : (
            <p className="mt-2 text-xs text-muted">{t`Save warranty details first to attach documents.`}</p>
          )
        ) : null}
        {documentError ? <p className="mt-2 text-xs text-danger" role="alert">{documentError}</p> : null}
      </div>
      <ConfirmDialog open={deleteId !== null} title={t`Remove warranty document?`} message={t`The file will no longer be attached to this warranty.`} confirmLabel={t`Remove`} tone="danger" pending={remove.isPending} error={remove.error} onCancel={() => { setDeleteId(null); remove.reset(); }} onConfirm={() => { if (deleteId !== null) remove.mutate(deleteId); }} />
    </section>
  );
}

function WarrantyInput({
  label,
  value,
  onChange,
  disabled,
  type = "text",
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
  type?: "text" | "date";
}) {
  const id = useId();
  return (
    <SettingsRow label={label} htmlFor={id}>
      <input
        id={id}
        className="desk-input min-w-0"
        type={type}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </SettingsRow>
  );
}

function formFromWarranty(warranty: Warranty | null): WarrantyForm {
  if (!warranty) return emptyForm;
  return {
    purchased_on: warranty.purchased_on ?? "",
    warranty_expires_on: warranty.warranty_expires_on ?? "",
    vendor_name: warranty.vendor_name ?? "",
    vendor_contact: warranty.vendor_contact ?? "",
  };
}

function payloadFromForm(form: WarrantyForm): WarrantyPayload {
  return {
    purchased_on: form.purchased_on || null,
    warranty_expires_on: form.warranty_expires_on || null,
    vendor_name: form.vendor_name.trim(),
    vendor_contact: form.vendor_contact.trim(),
  };
}

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}
