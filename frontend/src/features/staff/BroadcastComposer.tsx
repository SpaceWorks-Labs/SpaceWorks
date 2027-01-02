import { ph, plural, t } from "@lingui/core/macro";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { ConfirmDialog, ErrorBlock, ErrorText, Field } from "../../components/ui";
import { fieldErrors, isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { formatNumber } from "../../lib/format";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

const FORM_FIELDS = ["title", "body", "plan_id", "status", "machine_type_id"];

type Choice = { id: number; name: string };
type Options = { plans: Choice[]; machine_types: Choice[] };
type Result = { recipients: number; broadcast: { id: number }; replayed: boolean };
type Preview = { recipients: number; limit: number };

export function BroadcastComposer({ makerspaceId }: { makerspaceId: number }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  useUnsavedWork([title, body].some(Boolean));
  const [plan, setPlan] = useState("");
  const [status, setStatus] = useState("");
  const [machineType, setMachineType] = useState("");
  const [confirm, setConfirm] = useState(false);
  const client = useQueryClient();
  const path = `/notifications/broadcasts/${makerspaceId}`;
  const options = useQuery({ queryKey: ["broadcast-options", makerspaceId], queryFn: () => staffRequest<Options>(path) });
  const audience = {
    ...(plan ? { plan_id: Number(plan) } : {}), ...(status ? { status } : {}),
    ...(machineType ? { machine_type_id: Number(machineType) } : {}),
  };
  const search = new URLSearchParams(Object.entries(audience).map(([key, value]) => [key, String(value)]));
  const preview = useQuery({
    queryKey: ["broadcast-recipient-preview", makerspaceId, audience],
    queryFn: () => staffRequest<Preview>(`${path}/recipient-preview${search.size ? `?${search}` : ""}`),
    enabled: options.isSuccess,
    retry: false,
  });
  const send = useMutation({ mutationFn: () => staffRequest<Result>(path, {
    method: "POST", body: JSON.stringify({ title, body, ...audience }),
  }), onError: error => {
    const fields = fieldErrors(error);
    if (FORM_FIELDS.some(field => fields[field])) setConfirm(false);
  }, onSuccess: async () => {
    setConfirm(false); setTitle(""); setBody("");
    await Promise.all([
      client.invalidateQueries({ queryKey: ["notifications-inbox", makerspaceId] }),
      client.invalidateQueries({ queryKey: ["broadcast-history", makerspaceId] }),
    ]);
  } });
  const blocked = send.isPending || options.isLoading || options.isError;
  const overLimit = preview.data !== undefined && preview.data.recipients > preview.data.limit;
  const canSend = !blocked && preview.isSuccess && !overLimit;
  const previewCopy = preview.data
    ? plural(ph({ recipients: preview.data.recipients }), {
      one: "Estimated recipients: # eligible member.",
      other: "Estimated recipients: # eligible members.",
    }) : "";
  const errors = placeFieldErrors(send.error ?? preview.error, FORM_FIELDS);
  const previewFields = fieldErrors(preview.error);
  const previewFieldError = FORM_FIELDS.some(field => previewFields[field]);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (canSend && title.trim() && body.trim()) setConfirm(true);
  };
  const planName = options.data?.plans.find(row => row.id === Number(plan))?.name;
  const machineName = options.data?.machine_types?.find(row => row.id === Number(machineType))?.name;
  const conditions = [
    ...(planName ? [t`on the ${planName} plan`] : []),
    ...(status ? [status === "active" ? t`with a current term` : t`with a lapsed term`] : []),
    ...(machineName ? [t`with access to ${machineName}`] : []),
  ];
  const segment = conditions.reduce((joined, condition) => joined ? t`${joined} and ${condition}` : condition, "");
  const audienceCopy = conditions.length ? t`This will go to eligible members ${segment}.` : t`This will go to all eligible members in this space.`;
  return <><form onSubmit={submit} className="desk-panel mb-4 grid gap-3 p-5" aria-label={t`Member broadcast`}>
    <h2 className="title-panel">{t`Send a member announcement`}</h2>
    <p className="text-sm text-muted">{t`All selected conditions must match. Personal opt-outs and makerspace channel settings apply. Only active, unrestricted accounts receive announcements.`}</p>
    <fieldset className="grid gap-3 sm:grid-cols-3" disabled={blocked || confirm}>
      <Field label={t`Plan`} error={errors.on("plan_id")}><select className="desk-input" value={plan} onChange={(event) => setPlan(event.target.value)}><option value="">{t`All plans`}</option>{options.data?.plans.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
      <Field label={t`Plan status`} error={errors.on("status")}><select className="desk-input" value={status} onChange={(event) => setStatus(event.target.value)}><option value="">{t`Any plan status`}</option><option value="active">{t`Current term`}</option><option value="lapsed">{t`Lapsed term`}</option></select></Field>
      <Field label={t`Machine access`} error={errors.on("machine_type_id")}><select className="desk-input" value={machineType} onChange={(event) => setMachineType(event.target.value)}><option value="">{t`Any machine access`}</option>{(options.data?.machine_types ?? []).map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
      <Field className="sm:col-span-3" label={t`Title`} error={errors.on("title")}><input className="desk-input" required maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} /></Field>
      <Field className="sm:col-span-3" label={t`Message`} error={errors.on("body")}><textarea className="desk-input" required maxLength={12000} value={body} onChange={(event) => setBody(event.target.value)} /></Field>
    </fieldset>
    {options.isLoading ? <LogoLoader label={t`Loading segments…`} size={48} className="min-h-16 py-3" /> : null}
    {options.error ? <ErrorBlock error={options.error} onRetry={isRetryable(options.error) ? () => { void options.refetch(); } : undefined} /> : null}
    {preview.isLoading ? <LogoLoader label={t`Counting recipients…`} size={48} className="min-h-16 py-3" /> : null}
    {preview.error && !previewFieldError ? <ErrorBlock error={preview.error} onRetry={() => { void preview.refetch(); }} /> : null}
    {previewCopy ? <LiveStatus className="text-sm">{previewCopy}</LiveStatus> : null}
    {overLimit && preview.data ? <ErrorText message={t`Choose a segment of at most ${ph({ limit: formatNumber(preview.data.limit) })} members.`} /> : null}
    {!confirm && send.error && errors.general ? <ErrorText message={errors.general} /> : null}
    <button type="submit" className="desk-button-primary w-fit" disabled={!canSend || confirm || !title.trim() || !body.trim()}>{send.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send announcement`}</button>
    {send.data ? <LiveStatus className="text-sm">{send.data.replayed
      ? t`This announcement was already queued for ${ph({ recipients: formatNumber(send.data.recipients) })} eligible members.`
      : t`Announcement queued for ${ph({ recipients: formatNumber(send.data.recipients) })} eligible members. Delivery follows their channel preferences.`}</LiveStatus> : null}
  </form>
    <ConfirmDialog open={confirm} title={t`Send this announcement?`}
      message={`${audienceCopy} ${previewCopy}`.trim()}
      confirmLabel={send.isPending ? t`Sending…` : send.error && isRetryable(send.error) ? t`Retry` : t`Send announcement`}
      confirmDisabled={!canSend}
      pending={send.isPending} error={send.error}
      onCancel={() => { send.reset(); setConfirm(false); }} onConfirm={() => { if (canSend) send.mutate(); }} />
  </>;
}
