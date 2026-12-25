import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock, Modal } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { placeFieldErrors } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import { useSubjectOptions } from "../repairs/subjectsApi";
import {
  CHANNEL_LABELS, useArchiveTechnician, useOptInLink, useSaveTechnician, useWithdrawConsent,
  type Channel, type CoverageRow, type OptInLink, type Technician, type TechnicianInput,
} from "./techniciansApi";
import { BoxArt } from "../../../components/BoxSpinner";

type Candidate = { person_id: number; name: string; is_technician: boolean };
const CHANNELS = Object.keys(CHANNEL_LABELS()) as Channel[];

/** Add or change one technician. An in-house person's coverage is their Technician scope, so
 *  only the Space Manager sets it; a contractor's coverage only pre-selects them. */
export function TechnicianForm({ makerspaceId, technician, canSetCoverage, onClose }: {
  makerspaceId: number; technician: Technician | null; canSetCoverage: boolean; onClose: () => void;
}) {
  const save = useSaveTechnician(makerspaceId);
  const [kind, setKind] = useState<"external" | "in_house">(technician?.kind ?? "external");
  const [person, setPerson] = useState("");
  const [initial] = useState(() => ({
    fields: { name: technician?.name ?? "", email: technician?.email ?? "", phone: technician?.phone ?? "",
      telegram_handle: technician?.telegram_handle ?? "", notes: technician?.notes ?? "" },
    channels: technician?.channels ?? ["email"] as Channel[],
    coverage: technician?.coverage ?? [],
  }));
  const [form, setForm] = useState(initial.fields);
  const [channels, setChannels] = useState(initial.channels);
  const [coverage, setCoverage] = useState(initial.coverage);
  const isMasked = (name: keyof typeof form) => Boolean(technician?.pii_masked)
    && (name === "email" || name === "phone" || name === "telegram_handle");
  const candidates = useQuery({ queryKey: ["technicians", makerspaceId, "candidates"], enabled: !technician && kind === "in_house",
    queryFn: () => staffRequest<Candidate[]>(`/admin/makerspaces/${makerspaceId}/technicians/candidates`) });
  const types = useQuery({ queryKey: ["machine-types", makerspaceId, "technicians"],
    queryFn: () => staffRequest<{ id: number; name: string }[]>(`/admin/makerspace/${makerspaceId}/machine-types`) });
  const rooms = useSubjectOptions(makerspaceId, "bookable_space");
  const coverageEditable = (technician?.kind ?? kind) === "external" || canSetCoverage;
  const has = (row: CoverageRow) => coverage.some(item => item.kind === row.kind && (item.id ?? null) === (row.id ?? null));
  const flip = (row: CoverageRow) => setCoverage(current => has(row)
    ? current.filter(item => !(item.kind === row.kind && (item.id ?? null) === (row.id ?? null))) : [...current, row]);
  // UX-B: a 400 sits on the field it names; anything else (channels, coverage, a refusal) stays in the alert.
  const placed = placeFieldErrors(save.error, ["name", "email", "phone", "telegram_handle", "notes", "person_id"]);
  const wire = wireFieldErrors(placed.on, useId());
  const field = (name: keyof typeof form, label: string, type = "text") => <label className="eyebrow grid gap-1">{label}
    <input className="desk-input" type={type} disabled={isMasked(name)} value={isMasked(name) ? "" : form[name]} onChange={event => setForm(current => ({ ...current, [name]: event.target.value }))}
      {...wire(name).control} />{wire(name).message}</label>;
  const body: TechnicianInput = {};
  for (const name of Object.keys(form) as (keyof typeof form)[]) {
    if (!isMasked(name) && (!technician || form[name] !== initial.fields[name])) body[name] = form[name];
  }
  if (!technician || channels.length !== initial.channels.length || channels.some(channel => !initial.channels.includes(channel))) {
    body.channels = channels;
  }
  if (coverageEditable && (!technician || coverage.length !== initial.coverage.length || initial.coverage.some(row => !has(row)))) {
    body.coverage = coverage;
  }
  if (!technician && kind === "in_house") body.person_id = Number(person);
  const ready = (kind === "in_house" && !technician ? !!person : !!form.name.trim()) && Object.keys(body).length > 0;
  // The dialog notices typed text by itself, but not a ticked channel, a covered machine type or a chosen person.
  const changed = technician ? Object.keys(body).length > 0
    : Boolean(person) || JSON.stringify([form, channels, coverage]) !== JSON.stringify([initial.fields, initial.channels, initial.coverage]);
  return <Modal open confirmDiscard={changed ? t`Your unsaved changes will be lost.` : undefined} title={technician ? technician.name : t`Add technician`} onClose={onClose}>
    <form className="grid gap-3" onSubmit={event => {
      event.preventDefault();
      if (!ready || save.isPending) return;
      save.mutate({ id: technician?.id, body }, { onSuccess: onClose });
    }}>
      {!technician ? <fieldset className="flex flex-wrap gap-4 text-sm"><legend className="eyebrow mb-1">{t`Who`}</legend>
        {(["external", "in_house"] as const).map(value => <label key={value} className="flex min-h-11 items-center gap-2">
          <input type="radio" name="kind" checked={kind === value} onChange={() => setKind(value)} />
          {value === "external" ? t`Outside contractor (no account)` : t`Someone on staff`}</label>)}
      </fieldset> : null}
      {!technician && kind === "in_house" ? <label className="eyebrow grid gap-1">{t`Person`}<select className="desk-input" value={person}
        onChange={event => setPerson(event.target.value)} {...wire("person_id").control}><option value="">{t`Choose`}</option>
        {(candidates.data ?? []).map(row => <option key={row.person_id} value={row.person_id}>{row.is_technician ? t`${ph({ name: row.name })} (Technician)` : row.name}</option>)}
      </select>{wire("person_id").message}</label> : field("name", t`Name`)}
      <div className="grid gap-3 sm:grid-cols-2">{field("email", t`Email`, "email")}{field("phone", t`Phone (for WhatsApp or SMS)`, "tel")}</div>
      {field("telegram_handle", t`Telegram handle (optional)`)}
      {technician?.pii_masked ? <p className="text-sm text-muted">{t`Open personal data access for this space first to edit contact details.`}</p> : null}
      <fieldset className="flex flex-wrap gap-4 text-sm"><legend className="eyebrow mb-1">{t`Send repairs by`}</legend>
        {CHANNELS.map(channel => <label key={channel} className="flex min-h-11 items-center gap-2">
          <input type="checkbox" checked={channel === "email" || channels.includes(channel)} disabled={channel === "email"}
            onChange={() => setChannels(current => current.includes(channel) ? current.filter(item => item !== channel) : [...current, channel])} />
          {CHANNEL_LABELS()[channel]}{channel !== "email" && technician && !technician.consent[channel] ? t` (needs opt-in)` : ""}</label>)}
      </fieldset>
      {coverageEditable ? <fieldset className="grid gap-1 text-sm"><legend className="eyebrow mb-1">{t`Covers`}</legend>
        <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={has({ kind: "inventory", id: null })}
          onChange={() => flip({ kind: "inventory", id: null })} />{t`All inventory items`}</label>
        {(types.data ?? []).map(row => <label key={`t${row.id}`} className="flex min-h-11 items-center gap-2"><input type="checkbox"
          checked={has({ kind: "machine_type", id: row.id })} onChange={() => flip({ kind: "machine_type", id: row.id })} />{row.name}</label>)}
        <ErrorBlock error={types.error} resource={t`machine types`} onRetry={() => void types.refetch()} />
        {rooms.options.map(row => <label key={`r${row.id}`} className="flex min-h-11 items-center gap-2"><input type="checkbox"
          checked={has({ kind: "room", id: row.id })} onChange={() => flip({ kind: "room", id: row.id })} />{row.label}</label>)}
        <ErrorBlock error={rooms.error} resource={t`rooms`} onRetry={rooms.retry} />
      </fieldset> : <p className="text-sm text-muted">{t`Only the Space Manager sets what an in-house technician covers.`}</p>}
      <label className="eyebrow grid gap-1">{t`Notes`}<textarea className="desk-input min-h-20" value={form.notes}
        onChange={event => setForm(current => ({ ...current, notes: event.target.value }))} {...wire("notes").control} />{wire("notes").message}</label>
      {technician ? <TechnicianExtras technician={technician} onArchived={onClose} /> : null}
      {placed.general ? <p role="alert" className="text-sm text-danger">{placed.general}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!ready || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}</button>
      </div>
    </form>
  </Modal>;
}

function TechnicianExtras({ technician, onArchived }: { technician: Technician; onArchived: () => void }) {
  const link = useOptInLink();
  const withdraw = useWithdrawConsent();
  const archive = useArchiveTechnician();
  const [sent, setSent] = useState<OptInLink | null>(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [confirmWithdraw, setConfirmWithdraw] = useState<Exclude<Channel, "email"> | null>(null);
  return <div className="grid gap-2 rounded-xl border border-line p-3 text-sm">
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-ghost" disabled={link.isPending}
        onClick={() => link.mutate(technician.id, { onSuccess: setSent })}>{t`Send chat opt-in link`}</button>
      {(["telegram", "whatsapp", "sms"] as const).filter(channel => technician.consent[channel]).map(channel =>
        <button key={channel} type="button" className="desk-button-ghost" disabled={withdraw.isPending} onClick={() => { withdraw.reset(); setConfirmWithdraw(channel); }}>
          {t`Stop ${ph({ channelLabel: CHANNEL_LABELS()[channel] })}`}</button>)}
      {confirmWithdraw ? <ConfirmDialog open title={t`Stop ${ph({ channelLabel: CHANNEL_LABELS()[confirmWithdraw] })} notifications?`}
        message={t`The technician will need to opt in again to receive these notifications.`}
        confirmLabel={t`Stop notifications`} pending={withdraw.isPending} error={withdraw.error}
        onCancel={() => setConfirmWithdraw(null)} onConfirm={() => withdraw.mutate(
          { id: technician.id, channel: confirmWithdraw }, { onSuccess: () => setConfirmWithdraw(null) },
        )} /> : null}
      {!technician.is_archived ? <button type="button" className="desk-button-danger" disabled={archive.isPending}
        onClick={() => setConfirmArchive(true)}>{t`Archive`}</button> : null}
      <ConfirmDialog open={confirmArchive} tone="danger" title={t`Archive ${ph({ technicianName: technician.name })}?`} confirmLabel={t`Archive`} pending={archive.isPending} error={archive.error}
        message={t`They can no longer be assigned repairs or maintenance. Their past work stays on the record.`}
        onCancel={() => setConfirmArchive(false)} onConfirm={() => archive.mutate(technician.id, { onSuccess: () => { setConfirmArchive(false); onArchived(); } })} />
    </div>
    {sent ? <p className="break-words">{sent.emailed ? t`Emailed. ` : ""}{t`Link: `}<span className="code-text">{sent.url}</span>.
      {t`For Telegram they send`} <span className="code-text">{sent.telegram_start}</span> {t`to your space's bot.`}</p> : null}
    {link.error || withdraw.error || archive.error ? <p role="alert" className="text-danger">
      {(link.error ?? withdraw.error ?? archive.error)?.message}</p> : null}
  </div>;
}
