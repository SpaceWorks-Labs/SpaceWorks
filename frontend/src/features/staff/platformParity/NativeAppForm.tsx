import { ph, t } from "@lingui/core/macro";
import { useState, type FormEvent } from "react";
import { ConfirmDialog, Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "../platformSpaces/ActionDialog";
import { useSaveNativeApp, type NativeApp, type NativeAppBody } from "./nativeAppsApi";
import { fieldError } from "./parityRequest";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedForm } from "../../../lib/unsavedWork";

const EMPTY: NativeAppBody = { makerspace: null, app_id: "", platform: "android", environment: "production", verifier_config_key: "",
  signing_identities: [], min_supported_version: null, status: "pending" };
const FIELDS = ["app_id", "platform", "environment", "verifier_config_key", "signing_identities", "min_supported_version", "status"];

/** Register an app identity, or change one when `row` is given. The server checks the id and signer format. */
export function NativeAppForm({ row, onDone }: { row?: NativeApp; onDone?: () => void }) {
  const save = useSaveNativeApp(row?.id ?? null);
  const [form, setForm] = useState<NativeAppBody>(row ? { makerspace: row.makerspace, app_id: row.app_id, platform: row.platform,
    environment: row.environment, verifier_config_key: row.verifier_config_key, signing_identities: row.signing_identities,
    min_supported_version: row.min_supported_version, status: row.status } : EMPTY);
  const [signers, setSigners] = useState((row?.signing_identities ?? []).join("\n"));
  useUnsavedForm([form, signers]);
  const set = <K extends keyof NativeAppBody>(name: K, value: NativeAppBody[K]) => setForm(current => ({ ...current, [name]: value }));
  const valid = form.app_id.trim() && form.verifier_config_key.trim() && signers.trim();
  const general = save.error && !FIELDS.some(name => fieldError(save.error, name)) ? actionErrorText(save.error) : "";
  // Revoking ends every sign-in the app issued and approving it again does not bring them back, so it asks first.
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const revoking = Boolean(row) && form.status === "revoked" && row?.status !== "revoked";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!valid || save.isPending) return;
    if (revoking) setConfirmRevoke(true); else send();
  };
  const send = () => {
    setConfirmRevoke(false);
    save.mutate({ ...form, app_id: form.app_id.trim(), min_supported_version: form.min_supported_version?.trim() || null,
      signing_identities: signers.split(/\s+/).filter(Boolean) }, { onSuccess: () => {
      toast(row ? t`App saved.` : t`App registered.`);
      if (!row) { setForm(EMPTY); setSigners(""); }
      onDone?.();
    } });
  };
  const select = (name: "platform" | "environment" | "status", options: [string, string][]) =>
    <select className="desk-input" value={form[name]} onChange={event => set(name, event.target.value as never)}>
      {options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>;
  return <form className="grid gap-4 p-3" aria-label={row ? t`Edit ${ph({ appId: row.app_id })}` : t`Register an app`} onSubmit={submit} noValidate>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Package or bundle ID`} error={fieldError(save.error, "app_id")}>
        <input className="desk-input" value={form.app_id} spellCheck={false} autoComplete="off" onChange={event => set("app_id", event.target.value)} />
      </Field>
      <Field label={t`Verifier name`} hint={t`The attestation setup this app uses.`} error={fieldError(save.error, "verifier_config_key")}>
        <input className="desk-input" value={form.verifier_config_key} spellCheck={false} onChange={event => set("verifier_config_key", event.target.value)} />
      </Field>
      <Field label={t`Platform`} error={fieldError(save.error, "platform")}>{select("platform", [["android", t`Android`], ["apple", t`Apple`]])}</Field>
      <Field label={t`Environment`} error={fieldError(save.error, "environment")}>
        {select("environment", [["production", t`Production`], ["development", t`Development`]])}</Field>
      <Field label={t`Status`} hint={t`Revoking ends every sign-in this app issued.`} error={fieldError(save.error, "status")}>
        {select("status", [["pending", t`Pending`], ["approved", t`Approved`], ["revoked", t`Revoked`]])}</Field>
      <Field label={t`Oldest supported version`} hint={t`For example 1.4.0. Blank for any.`} error={fieldError(save.error, "min_supported_version")}>
        <input className="desk-input" value={form.min_supported_version ?? ""} onChange={event => set("min_supported_version", event.target.value)} />
      </Field>
    </div>
    <Field label={t`Signer digests or App ID Prefix`} hint={t`One per line. Android: 1 to 5 SHA-256 distribution digests (never the upload key). Apple: exactly one App ID Prefix.`}
      error={fieldError(save.error, "signing_identities")}>
      <textarea className="desk-input min-h-24 code-text" value={signers} spellCheck={false} onChange={event => setSigners(event.target.value)} />
    </Field>
    {fieldError(save.error, "non_field_errors") ? <p role="alert" className="text-sm text-danger">{fieldError(save.error, "non_field_errors")}</p> : null}
    {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!valid || save.isPending}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : row ? t`Save app` : t`Register app`}</button>
      {row ? <button type="button" className="desk-button w-full sm:w-fit" disabled={save.isPending} onClick={onDone}>{t`Cancel`}</button> : null}
    </div>
    <ConfirmDialog open={confirmRevoke} tone="danger" title={t`Revoke ${ph({ appId: row?.app_id ?? "" })}?`} confirmLabel={t`Revoke app`}
      message={t`Everyone signed in through this app is signed out for good. Approving the app again does not bring those sign-ins back; people have to sign in again.`}
      onCancel={() => setConfirmRevoke(false)} onConfirm={send} />
  </form>;
}
