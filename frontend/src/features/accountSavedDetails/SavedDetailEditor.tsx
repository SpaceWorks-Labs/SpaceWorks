import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ActionControl, ConfirmDialog, Field } from "../../components/ui";
import { isVersionConflict, StructuredApiError } from "../../lib/api/errors";
import { deleteDetail, saveDetail } from "./api";
import { fields, textValue, typedValue } from "./fieldPresentation";
import { savedDetailsKey, type SavedField } from "./types";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedDraft } from "../../lib/unsavedWork";

export function SavedDetailEditor({ actorId, presentation, saved, version }: {
  actorId: number; presentation: typeof fields[number]; saved?: SavedField; version: number;
}) {
  const { label } = presentation;
  const client = useQueryClient();
  const [text, setText] = useState(textValue(saved?.value));
  const [contact, setContact] = useState(() => saved?.value && typeof saved.value === "object" && "name" in saved.value ? saved.value : { name: "", relationship: "", phone: "" });
  const [touched, setTouched] = useState(false);
  useUnsavedDraft(touched, [text, contact]);
  const [consent, setConsent] = useState(!presentation.sensitive);
  const [deleted, setDeleted] = useState(false);
  const [baseVersion, setBaseVersion] = useState(version);
  const [needsReview, setNeedsReview] = useState(false);
  const [deleteOperationId, setDeleteOperationId] = useState(() => crypto.randomUUID());
  // One ID per attempted command preserves a retry after a lost response. Editing
  // the draft resets it so an altered body never reuses a committed operation ID.
  const [operationId, setOperationId] = useState(() => crypto.randomUUID());
  const [confirmDelete, setConfirmDelete] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: savedDetailsKey(actorId) });
  const reloadIfStale = (error: Error) => {
    if (!isVersionConflict(error)) return;
    setNeedsReview(true);
    return refresh();
  };
  const update = useMutation({ mutationFn: () => saveDetail(presentation.key, presentation.key === "emergency_contact" ? contact : typedValue(presentation.key, text), { operation_id: operationId, expected_version: baseVersion }), onSuccess: result => { setTouched(false); setBaseVersion(result.version); setOperationId(crypto.randomUUID()); setDeleteOperationId(crypto.randomUUID()); return refresh(); }, onError: reloadIfStale });
  const remove = useMutation({ mutationFn: () => deleteDetail(presentation.key, { operation_id: deleteOperationId, expected_version: baseVersion }), onSuccess: result => { setBaseVersion(result.version); setDeleteOperationId(crypto.randomUUID()); setDeleted(true); setTouched(false); setText(""); setContact({ name: "", relationship: "", phone: "" }); return refresh(); }, onError: reloadIfStale });
  const pending = update.isPending || remove.isPending;
  const changed = () => { setTouched(true); setOperationId(crypto.randomUUID()); update.reset(); setDeleted(false); };
  const stale = version > baseVersion || needsReview;
  const valueError = update.error instanceof StructuredApiError && update.error.status === 400
    && update.error.code === "invalid_field_type" ? update.error.message : undefined;
  const generalError = remove.error ?? (valueError ? null : update.error);
  return <form className="grid gap-3 rounded-card border border-line p-4" onSubmit={event => { event.preventDefault(); if (!pending && consent && !stale) update.mutate(); }}>
    {version > baseVersion && !pending ? <LiveStatus as="div"><p>{t`This saved value changed. Your draft is still here.`}</p><button className="desk-button" type="button" onClick={() => { setText(textValue(saved?.value)); setContact(saved?.value && typeof saved.value === "object" && "name" in saved.value ? saved.value : { name: "", relationship: "", phone: "" }); setBaseVersion(version); setNeedsReview(false); setDeleteOperationId(crypto.randomUUID()); remove.reset(); changed(); setTouched(false); }}>{t`Review current saved value`}</button></LiveStatus> : null}
    {presentation.key === "emergency_contact" ? <fieldset className="grid gap-3"><legend className="font-semibold text-ink">{t`Emergency contact`}</legend>
      {valueError ? <p className="text-sm text-danger" role="alert">{valueError}</p> : null}
      {(["name", "relationship", "phone"] as const).map(key => <Field key={key} label={key === "name" ? t`Contact name` : key === "phone" ? t`Contact phone` : t`Relationship`}>
        <input className="desk-input" value={contact[key]} disabled={pending} onChange={e => { setContact({ ...contact, [key]: e.target.value }); changed(); }} />
      </Field>)}</fieldset> : <Field label={presentation.label} error={valueError} hint={presentation.sensitive ? t`Sensitive · private to your account until you submit it to an event.` : t`Private saved detail. Your sign-in details and public profile stay separate.`}>
        {presentation.multiline ? <textarea className="desk-input" value={text} disabled={pending} onChange={e => { setText(e.target.value); changed(); }} /> : <input className="desk-input" type={presentation.type || "text"} value={text} disabled={pending} onChange={e => { setText(e.target.value); changed(); }} />}
      </Field>}
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={consent} disabled={pending} onChange={e => { setConsent(e.target.checked); changed(); }} />{t`Save to my private details`}</label>
    <div className="flex flex-wrap gap-2"><ActionControl primary submit action={{ label: t`Save “${label}”`, disabled: pending || !consent || stale,
      disabledReason: pending ? undefined : stale ? t`Review the current saved value first.` : t`Tick “Save to my private details” first.` }} />
      {saved?.value != null ? <button className="desk-button-danger-outline" disabled={pending || stale} type="button" onClick={() => setConfirmDelete(true)}>{t`Delete “${label}”…`}</button> : null}</div>
    {generalError ? <p role="alert" className="text-danger">{generalError.message}</p> : null}
    {/* UX-PRO M2: a saved detail is deleted only after a confirm that names it. */}
    <ConfirmDialog open={confirmDelete} tone="danger" title={t`Delete “${label}” from your saved details?`}
      message={t`It is removed from your private details. Answers you already submitted to events are not changed.`} confirmLabel={t`Delete`}
      pending={remove.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => {
        if (stale) { setConfirmDelete(false); return; }
        if (!pending) remove.mutate(undefined, { onSettled: () => setConfirmDelete(false) });
      }} />
    {update.isSuccess || deleted ? <LiveStatus className="text-success-ink">{deleted ? t`Saved detail deleted. Submitted event answers follow their event’s retention policy.` : t`Saved detail updated.`}</LiveStatus> : null}
  </form>;
}
