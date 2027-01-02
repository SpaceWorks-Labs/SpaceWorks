import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ConfirmDialog } from "../../../components/ui/ConfirmDialog";
import { ErrorText, Field } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { apiError, isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { TELEMETRY_DOCS_URL } from "./TelemetryProviderHelp";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useServerDraft } from "../../../lib/useServerDraft";

type FirebasePublic = { api_key: string; auth_domain: string; project_id: string; app_id: string; messaging_sender_id: string; measurement_id: string; vapid_public_key: string };
type State = { configured: boolean; config: FirebasePublic | null };
const empty = (): FirebasePublic => ({ api_key: "", auth_domain: "", project_id: "", app_id: "", messaging_sender_id: "", measurement_id: "", vapid_public_key: "" });
const path = "/admin/platform/firebase-web-settings";

/** Public web SDK identifiers only. FCM service credentials remain in platform push settings. */
export function PublicFirebaseSettings() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["platform-firebase-web-settings"], queryFn: () => staffRequest<State>(path), retry: false });
  const save = useMutation({ mutationFn: (config: FirebasePublic | null) => staffRequest<State>(path, { method: "PATCH", body: JSON.stringify({ config }) }),
    onSuccess: async (_data, sent) => {
      void client.invalidateQueries({ queryKey: ["audit"] });
      await client.invalidateQueries({ queryKey: ["platform-firebase-web-settings"] });
      if (sent) saved(sent); else reset();
    } });
  const { value: draft, set: setDraft, saved, reset } = useServerDraft<FirebasePublic | null>(query.data ? query.data.config ?? empty() : null);
  // UX-B: clearing switches off web push and Firebase telemetry for every space, so it is confirmed first.
  const [confirmClear, setConfirmClear] = useState(false);
  if (query.isPending) return <LogoLoader label={t`Loading Firebase web settings…`} />;
  if (query.error) return <QueryErrors queries={[query]} />;
  if (query.error || !draft) return <p role="alert">{t`Firebase web settings could not load.`}</p>;
  const fields: { key: keyof FirebasePublic; label: string; required?: boolean }[] = [
    { key: "api_key", label: t`Web API key`, required: true }, { key: "auth_domain", label: t`Auth domain` },
    { key: "project_id", label: t`Firebase project ID`, required: true }, { key: "app_id", label: t`Web app ID`, required: true },
    { key: "messaging_sender_id", label: t`Messaging sender ID`, required: true }, { key: "measurement_id", label: t`Measurement ID` },
    { key: "vapid_public_key", label: t`VAPID public key`, required: true },
  ];
  const incomplete = fields.some(field => field.required && !draft[field.key].trim());
  const configError = save.error instanceof StructuredApiError && save.error.status === 400 ? save.error.body.config : undefined;
  const fieldError = configError && typeof configError === "object" && !Array.isArray(configError) ? apiError(400, configError) : save.error;
  const errors = placeFieldErrors(fieldError, fields.map(field => field.key));
  const submit = () => { if (!save.isPending && !incomplete) save.mutate(draft); };
  const clear = () => { if (!save.isPending) save.mutate(null, { onSuccess: () => setConfirmClear(false) }); };
  return <section className="grid gap-3 rounded-xl border border-line p-4" aria-labelledby="firebase-web-title">
    <h2 id="firebase-web-title" className="title-section">{t`Firebase web notifications`}</h2>
    <p>{t`These public web identifiers must match the platform push project. Service-account credentials are managed separately.`}</p>
    <p className="text-sm text-muted">{t`Firebase Analytics and Performance also read this configuration; Firebase's origins must be in the operator's allow-list (WEB_TELEMETRY_ALLOWED_ORIGINS).`}{" "}
      <a className="desk-link" href={TELEMETRY_DOCS_URL} target="_blank" rel="noreferrer">{t`Provider guide ↗`}</a></p>
    <p>{query.data?.configured ? t`Configured` : t`Not configured`}</p>
    {fields.map(field => <Field key={field.key} label={field.label} error={errors.on(field.key)}>
      <input className="desk-input" value={draft[field.key]} required={field.required} onChange={event => setDraft({ ...draft, [field.key]: event.target.value })} />
    </Field>)}
    <div className="flex flex-wrap gap-2"><button type="button" className="desk-button-primary" disabled={save.isPending || incomplete} onClick={submit}>{t`Save Firebase web settings`}</button>
      <button type="button" className="desk-button" disabled={save.isPending || !query.data?.configured} onClick={() => { save.reset(); setConfirmClear(true); }}>{t`Clear Firebase web settings`}</button></div>
    <ConfirmDialog open={confirmClear} tone="danger" title={t`Clear Firebase web settings?`} confirmLabel={save.error && isRetryable(save.error) ? t`Retry` : t`Clear`} pending={save.isPending} error={save.error}
      message={t`Browser notifications, Firebase Analytics and Performance stop for every space on this platform until the settings are entered again.`}
      onCancel={() => { setConfirmClear(false); save.reset(); }} onConfirm={clear} />
    {!confirmClear && errors.general ? <ErrorText message={errors.general} onRetry={!incomplete && isRetryable(save.error) ? submit : undefined} /> : null}
    {save.isSuccess ? <LiveStatus>{t`Firebase web settings saved.`}</LiveStatus> : null}
  </section>;
}
