import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { Field } from "../../../components/ui";
import type { MemberUnit } from "../../staff/units/unitsApi";
import type { NoticeAudience, NoticeInput, StaffNotice } from "./api";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Draft = { title: string; body: string; link_url: string; link_label: string; pinned: boolean; audience: NoticeAudience; unit: string;
  starts: string; ends: string };

const blank: Draft = { title: "", body: "", link_url: "", link_label: "", pinned: false, audience: "members", unit: "", starts: "", ends: "" };
const fromNotice = (notice: StaffNotice): Draft => ({ title: notice.title, body: notice.body, link_url: notice.link_url,
  link_label: notice.link_label, pinned: notice.pinned, audience: notice.audience, unit: notice.unit ? String(notice.unit) : "", starts: notice.starts_local ?? "", ends: notice.ends_local ?? "" });

/** Post a notice, or edit one: a blank start means "now", a blank end means "until removed". Mount with `key`. */
export function NoticeForm({ editing, busy, error, onSubmit, onCancel, units = [], unitLimited = false }: {
  editing: StaffNotice | null; busy: boolean; error: unknown; onSubmit: (input: NoticeInput) => void; onCancel: () => void;
  /** The units this staff member may post to; `unitLimited` staff must pick one of them (decision 2242). */
  units?: Pick<MemberUnit, "id" | "name">[]; unitLimited?: boolean;
}) {
  const [draft, setDraft] = useState<Draft>(editing ? fromNotice(editing) : blank);
  useUnsavedWork(JSON.stringify(draft) !== JSON.stringify(editing ? fromNotice(editing) : blank));
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((current) => ({ ...current, [key]: value }));
  const errors = placeFieldErrors(error, ["title", "body", "link_url", "link_label", "starts_local", "starts_at", "ends_local", "ends_at", "unit"], error ? guestErrorText(error) : "");
  const unit = draft.unit || (unitLimited && units[0] ? String(units[0].id) : "");
  // Who a notice is for is chosen once, when it is posted; an edit only moves a whole-space notice between its audiences.
  const choices = !editing ? units : editing.unit ? [{ id: editing.unit, name: editing.unit_name ?? "" }] : [];
  const wholeSpace = !unitLimited && !editing?.unit;
  const submit = () => onSubmit({
    ...(!editing && units.length ? { unit: unit ? Number(unit) : null } : {}),
    title: draft.title.trim(), body: draft.body.trim(), link_url: draft.link_url.trim(), link_label: draft.link_label.trim(),
    pinned: draft.pinned, audience: unit ? "members" : draft.audience,
    // The server reads these as the space's own wall clock (decision 627), so they never depend on the browser's zone.
    ...(draft.starts ? { starts_local: draft.starts } : editing ? { starts_at: new Date().toISOString() } : {}),
    ...(draft.ends ? { ends_local: draft.ends } : { ends_at: null }),
  });
  return <form className="grid gap-3 rounded-2xl border border-line bg-panel p-4" aria-label={editing ? t`Edit notice` : t`Post a notice`}
    onSubmit={(event) => { event.preventDefault(); submit(); }}>
    <Field label={t`Title`} error={errors.on("title")}><input className="desk-input" maxLength={120} required value={draft.title} onChange={(event) => set("title", event.target.value)} /></Field>
    <Field label={t`Text`} optional error={errors.on("body")}><textarea className="desk-input min-h-24" maxLength={2000} value={draft.body} onChange={(event) => set("body", event.target.value)} /></Field>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Link`} optional hint={t`Starts with https://`} error={errors.on("link_url")}><input className="desk-input" type="url" maxLength={500} value={draft.link_url} onChange={(event) => set("link_url", event.target.value)} /></Field>
      <Field label={t`Link label`} optional error={errors.on("link_label")}><input className="desk-input" maxLength={60} value={draft.link_label} onChange={(event) => set("link_label", event.target.value)} /></Field>
    </div>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Who sees it`} error={errors.on("unit")}>
        <select className="desk-input" value={unit ? `unit:${unit}` : draft.audience} onChange={(event) => { const value = event.target.value;
          setDraft((current) => value.startsWith("unit:") ? { ...current, audience: "members", unit: value.slice(5) } : { ...current, audience: value as NoticeAudience, unit: "" }); }}>
          {wholeSpace ? <><option value="members">{t`Members`}</option><option value="public">{t`Everyone, including the public page`}</option></> : null}
          {choices.map((row) => <option key={row.id} value={`unit:${row.id}`}>{t`Members of ${ph({ unitName: row.name })}`}</option>)}
        </select>
      </Field>
      <label className="flex min-h-11 items-center gap-2 self-end text-sm font-semibold text-ink">
        <input type="checkbox" checked={draft.pinned} onChange={(event) => set("pinned", event.target.checked)} />{t`Pin to the top and tell members`}
      </label>
    </div>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Shows from`} optional hint={t`Blank means now.`} error={errors.on("starts_local") ?? errors.on("starts_at")}><input className="desk-input" type="datetime-local" value={draft.starts} onChange={(event) => set("starts", event.target.value)} /></Field>
      <Field label={t`Shows until`} optional hint={t`Blank means until you remove it.`} error={errors.on("ends_local") ?? errors.on("ends_at")}><input className="desk-input" type="datetime-local" value={draft.ends} onChange={(event) => set("ends", event.target.value)} /></Field>
    </div>
    {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-primary min-h-11" disabled={busy || !draft.title.trim()}>{busy ? t`Saving…` : editing ? t`Save changes` : t`Post notice`}</button>
      {editing ? <button type="button" className="desk-button-ghost min-h-11" onClick={onCancel}>{t`Cancel`}</button> : null}
    </div>
  </form>;
}
