import { formatDate } from "../../../lib/format";
import { formatMoney } from "../../../lib/money";
import { fieldErrors } from "../../../lib/api/errors";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field, ListRow, Modal, StatusPill } from "../../../components/ui";
import { donationStaffApi, donationStaffKeys, type CampaignInput, type StaffCampaign } from "./staffDonationsApi";
import { fundraisingError } from "./staffSponsorsApi";

const blank: CampaignInput = { kind: "campaign", name: "", slug: "", description: "", goal_amount: null, starts_at: null,
  ends_at: null, is_active: true, is_public: true };
const slugify = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80);
const local = (value: string | null) => {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};
const iso = (value: string) => value ? new Date(value).toISOString() : null;

function CampaignForm({ makerspaceId, campaign, onClose }: { makerspaceId: number; campaign?: StaffCampaign; onClose: () => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState<CampaignInput>(campaign ? { ...campaign } : blank);
  const save = useMutation({
    mutationFn: () => campaign ? donationStaffApi.updateCampaign(makerspaceId, campaign.id, form)
      : donationStaffApi.createCampaign(makerspaceId, { ...form, slug: form.slug || slugify(form.name) }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: donationStaffKeys.campaigns(makerspaceId) }); onClose(); },
  });
  const set = (patch: Partial<CampaignInput>) => setForm(current => ({ ...current, ...patch }));
  const problems = fieldErrors(save.error);
  const general = save.error && !["name", "slug", "goal_amount", "starts_at", "ends_at", "description"].some(key => problems[key])
    ? fundraisingError(save.error) : "";
  return <Modal open onClose={onClose} title={campaign ? t`Edit campaign` : t`New campaign or fund`}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); save.mutate(); }}>
      <Field label={t`Kind`}><select className="desk-input" value={form.kind} onChange={event => set({ kind: event.target.value as CampaignInput["kind"] })}>
        <option value="campaign">{t`Campaign (a goal and a window)`}</option><option value="fund">{t`Fund (always open)`}</option></select></Field>
      <Field label={t`Name`} error={problems.name ?? problems.slug}><input className="desk-input" required maxLength={120} value={form.name}
        onChange={event => set({ name: event.target.value })} /></Field>
      <Field label={t`Description`}><textarea className="desk-input" rows={3} value={form.description}
        onChange={event => set({ description: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={t`Goal (optional)`} error={problems.goal_amount}><input className="desk-input tabular-nums" inputMode="decimal" value={form.goal_amount ?? ""}
          onChange={event => set({ goal_amount: event.target.value || null })} /></Field>
        <Field label={t`Opens`} error={problems.starts_at}><input className="desk-input" type="datetime-local" value={local(form.starts_at)}
          onChange={event => set({ starts_at: iso(event.target.value) })} /></Field>
        <Field label={t`Closes`} error={problems.ends_at}><input className="desk-input" type="datetime-local" value={local(form.ends_at)}
          onChange={event => set({ ends_at: iso(event.target.value) })} /></Field>
      </div>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active}
        onChange={event => set({ is_active: event.target.checked })} />{t`Taking gifts`}</label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.is_public}
        onChange={event => set({ is_public: event.target.checked })} />{t`Shown on the donation page`}</label>
      {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
      <div className="flex justify-end gap-2"><button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button" disabled={save.isPending}>{save.isPending ? t`Saving…` : t`Save`}</button></div>
    </form>
  </Modal>;
}

/** Campaigns (a goal and a window) and funds (always open) a gift can go to. */
export function CampaignsEditor({ makerspaceId, campaigns, canRecord }: {
  makerspaceId: number; campaigns: StaffCampaign[]; canRecord: boolean;
}) {
  const [editing, setEditing] = useState<StaffCampaign | "new" | null>(null);
  return <div className="grid gap-4">
    {canRecord ? <button type="button" className="desk-button justify-self-start" onClick={() => setEditing("new")}>{t`New campaign`}</button> : null}
    {!campaigns.length ? <EmptyState message={t`No campaigns yet. Gifts go to the space in general.`} /> : null}
    {campaigns.map(row => <ListRow key={row.id} title={row.name} identity={{ kind: "icon", icon: "Info", tone: "neutral" }}
      meta={[row.kind === "fund" ? t`Fund` : t`Campaign`, row.goal_amount ? t`Goal ${ph({ goalAmount: formatMoney(row.goal_amount, row.currency) })}` : "",
        row.ends_at ? t`Closes ${ph({ endsAt: formatDate(row.ends_at) })}` : ""].filter(Boolean).join(" · ")}
      right={<div className="flex items-center gap-2"><StatusPill label={row.is_active ? t`Open` : t`Closed`} tone={row.is_active ? "success" : "neutral"} />
        {canRecord ? <button type="button" className="desk-button-ghost" onClick={() => setEditing(row)}>{t`Edit`}</button> : null}</div>} />)}
    {editing ? <CampaignForm makerspaceId={makerspaceId} campaign={editing === "new" ? undefined : editing}
      onClose={() => setEditing(null)} /> : null}
  </div>;
}
