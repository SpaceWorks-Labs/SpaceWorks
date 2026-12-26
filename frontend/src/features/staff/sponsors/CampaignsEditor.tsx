import { formatDate } from "../../../lib/format";
import { currencyExponent, formatMoney } from "../../../lib/money";
import { amountProblem, typedAmount } from "../../../lib/decimalAmount";
import { readTypedAmount } from "../../../lib/typedNumber";
import { useSpaceCurrency } from "../../../lib/useSpaceCurrency";
import { fieldErrors } from "../../../lib/api/errors";
import { useTenantPath } from "../../../lib/tenant";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field, ListRow, Modal, StatusPill } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { campaignStatus, donationStaffApi, donationStaffKeys, type CampaignInput, type StaffCampaign } from "./staffDonationsApi";
import { fundraisingError } from "./staffSponsorsApi";
import { EventTimeInput } from "../../events/EventTimeInput";

const blank: CampaignInput = { kind: "campaign", name: "", slug: "", description: "", goal_amount: null, starts_at: null,
  ends_at: null, is_active: true, is_public: true };

function CampaignForm({ makerspaceId, campaign, onClose }: { makerspaceId: number; campaign?: StaffCampaign; onClose: () => void }) {
  const client = useQueryClient();
  const spaceCurrency = useSpaceCurrency(makerspaceId, !campaign).currency;
  const currency = campaign ? campaign.currency : spaceCurrency;
  const [form, setForm] = useState<CampaignInput>(campaign ? { ...campaign,
    goal_amount: campaign.goal_amount && typedAmount(campaign.goal_amount, currencyExponent(campaign.currency)) } : blank);
  // "5.000" is refused in a dollar space, never saved as 5.00; an empty goal means none (line-web-04b r6 F2).
  const goal = readTypedAmount(form.goal_amount ?? "", currency, campaign?.goal_amount);
  const goalProblem = goal.state === "unreadable" || (goal.state === "number" && goal.value < 0) ? amountProblem(currency) : undefined;
  const sent = () => ({ ...form, goal_amount: goal.state === "number" ? goal.exact : null });
  const save = useMutation({
    mutationFn: () => campaign ? donationStaffApi.updateCampaign(makerspaceId, campaign.id, sent())
      : donationStaffApi.createCampaign(makerspaceId, sent()),  // the server names the link
    onSuccess: () => { void client.invalidateQueries({ queryKey: donationStaffKeys.campaigns(makerspaceId) }); onClose(); },
  });
  const set = (patch: Partial<CampaignInput>) => setForm(current => ({ ...current, ...patch }));
  const problems = fieldErrors(save.error);
  const general = save.error && !["name", "slug", "goal_amount", "starts_at", "ends_at", "description"].some(key => problems[key])
    ? fundraisingError(save.error) : "";
  return <Modal open onClose={onClose} title={campaign ? t`Edit campaign` : t`New campaign or fund`}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (!goalProblem) save.mutate(); }}>
      <Field label={t`Kind`}><select className="desk-input" value={form.kind} onChange={event => set({ kind: event.target.value as CampaignInput["kind"] })}>
        <option value="campaign">{t`Campaign (a goal and a window)`}</option><option value="fund">{t`Fund (always open)`}</option></select></Field>
      <Field label={t`Name`} error={problems.name ?? problems.slug}><input className="desk-input" required maxLength={120} value={form.name}
        onChange={event => set({ name: event.target.value })} /></Field>
      <Field label={t`Description`}><textarea className="desk-input" rows={3} value={form.description}
        onChange={event => set({ description: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={t`Goal (optional)`} error={goalProblem ?? problems.goal_amount}><input className="desk-input tabular-nums" inputMode="decimal" value={form.goal_amount ?? ""}
          onChange={event => set({ goal_amount: event.target.value || null })} /></Field>
        <EventTimeInput label={t`Opens`} value={form.starts_at} error={problems.starts_at} onChange={starts_at => set({ starts_at })} />
        <EventTimeInput label={t`Closes`} value={form.ends_at} error={problems.ends_at} onChange={ends_at => set({ ends_at })} />
      </div>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active}
        onChange={event => set({ is_active: event.target.checked })} />{t`Taking gifts`}</label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.is_public}
        onChange={event => set({ is_public: event.target.checked })} />{t`Shown on the donation page`}</label>
      {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
      <div className="flex justify-end gap-2"><button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button" disabled={save.isPending || Boolean(goalProblem)}>{save.isPending ? t`Saving…` : t`Save`}</button></div>
    </form>
  </Modal>;
}

/** Campaigns (a goal and a window) and funds (always open) a gift can go to. */
export function CampaignsEditor({ makerspaceId, makerspaceSlug, campaigns, canRecord }: {
  makerspaceId: number; makerspaceSlug?: string; campaigns: StaffCampaign[]; canRecord: boolean;
}) {
  const [editing, setEditing] = useState<StaffCampaign | "new" | null>(null);
  return <div className="grid gap-4">
    {canRecord ? <button type="button" className="desk-button justify-self-start" onClick={() => setEditing("new")}>{t`New campaign`}</button> : null}
    {!campaigns.length ? <EmptyState message={t`No campaigns yet. Gifts go to the space in general.`} /> : null}
    {campaigns.map(row => <div key={row.id} className="grid gap-2"><ListRow title={row.name} identity={{ kind: "icon", icon: "Info", tone: "neutral" }}
      meta={[row.kind === "fund" ? t`Fund` : t`Campaign`, row.goal_amount ? t`Goal ${ph({ goalAmount: formatMoney(row.goal_amount, row.currency) })}` : "",
        row.ends_at ? t`Closes ${ph({ endsAt: formatDate(row.ends_at) })}` : ""].filter(Boolean).join(" · ")}
      right={<div className="flex items-center gap-2"><CampaignPill row={row} />
        {canRecord ? <button type="button" className="desk-button-ghost" onClick={() => setEditing(row)}>{t`Edit`}</button> : null}</div>} />
      {makerspaceSlug ? <CampaignLink makerspaceSlug={makerspaceSlug} row={row} /> : null}</div>)}
    {editing ? <CampaignForm makerspaceId={makerspaceId} campaign={editing === "new" ? undefined : editing}
      onClose={() => setEditing(null)} /> : null}
  </div>;
}

function CampaignPill({ row }: { row: StaffCampaign }) {
  const state = campaignStatus(row);
  const label = state === "open" ? t`Open` : state === "ended" ? t({ id: "fundraising.campaign.ended", message: "Ended" })
    : state === "scheduled" ? t({ id: "fundraising.campaign.scheduled", message: "Not yet open" }) : t`Closed`;
  return <StatusPill label={label} tone={state === "open" ? "success" : "neutral"} />;
}

/** The address to send supporters, or why there is none to send. */
function CampaignLink({ makerspaceSlug, row }: { makerspaceSlug: string; row: StaffCampaign }) {
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  const spacePath = useTenantPath(makerspaceSlug, "central");
  if (!row.is_public || campaignStatus(row) !== "open") {
    return <p className="text-sm text-muted">{!row.is_public
      ? t({ id: "fundraising.campaign.linkHidden", message: "No public link: not shown on the donation page." })
      : t({ id: "fundraising.campaign.linkClosed", message: "No public link while it is not taking gifts." })}</p>;
  }
  const url = `${window.location.origin}${spacePath(`donate/campaign/${encodeURIComponent(row.slug)}`)}`;
  return <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm">
    <a className="min-w-0 break-all underline" href={url} target="_blank" rel="noreferrer">{url}</a>
    <button type="button" className="desk-button-ghost min-h-11" onClick={() => void Promise.resolve()
      .then(() => navigator.clipboard.writeText(url)).then(() => setCopied("yes"), () => setCopied("failed"))}>
      {t({ id: "fundraising.campaign.copyLink", message: "Copy link" })}</button>
    <LiveStatus as="span">{copied === "yes" ? t({ id: "fundraising.campaign.linkCopied", message: "Link copied" })
      : copied === "failed" ? t({ id: "fundraising.campaign.copyFailed", message: "Could not copy. Select the address instead." }) : null}</LiveStatus>
  </div>;
}
