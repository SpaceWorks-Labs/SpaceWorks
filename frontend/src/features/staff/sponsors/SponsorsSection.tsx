import { formatDate } from "../../../lib/format";
import { isRetryable } from "../../../lib/api/errors";
import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, DetailDrawer, EmptyState, ErrorBlock, ListRow, StatusPill, Tabs } from "../../../components/ui";
import { ImageUploader } from "../ImageUploader";
import { SponsorCharges, SponsorEventLinks } from "./SponsorMoneyAndEvents";
import { SponsorForm } from "./SponsorForm";
import { SponsorPerks } from "./SponsorPerks";
import { fundraisingError, sponsorApi, sponsorKeys, type Sponsor } from "./staffSponsorsApi";
import { TiersEditor } from "./TiersEditor";

function SponsorDrawer({ makerspaceId, sponsor, canRecord, moneyOn, onEdit, onClose }: {
  makerspaceId: number; sponsor: Sponsor; canRecord: boolean; moneyOn: boolean; onEdit: () => void; onClose: () => void;
}) {
  const [confirmArchive, setConfirmArchive] = useState(false);
  const client = useQueryClient();
  const refresh = () => void client.invalidateQueries({ queryKey: ["staff-sponsors", makerspaceId] });
  const archive = useMutation({ mutationFn: () => sponsorApi.archive(makerspaceId, sponsor.id, !sponsor.archived_at),
    onSuccess: () => { refresh(); onClose(); } });
  return <DetailDrawer open title={sponsor.name} onClose={onClose}><div className="grid gap-6">
    <dl className="grid gap-2 text-sm">
      {sponsor.tier_name ? <div><dt className="text-muted">{t`Tier`}</dt><dd>{sponsor.tier_name}</dd></div> : null}
      {sponsor.contact_name || sponsor.contact_email ? <div><dt className="text-muted">{t`Contact (private)`}</dt>
        <dd>{[sponsor.contact_name, sponsor.contact_email, sponsor.contact_phone].filter(Boolean).join(" · ")}</dd></div> : null}
      <div><dt className="text-muted">{t`Sponsor wall`}</dt><dd>{sponsor.show_on_wall ? t`Shown` : t`Hidden`}</dd></div>
    </dl>
    {canRecord ? <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" onClick={onEdit}>{t`Edit`}</button>
      <button type="button" className="desk-button-ghost" disabled={archive.isPending} onClick={() => sponsor.archived_at ? archive.mutate() : setConfirmArchive(true)}>
        {archive.isPending ? t`Saving…` : sponsor.archived_at ? t`Restore` : t`Archive`}</button></div> : null}
    <ConfirmDialog open={confirmArchive} title={t`Archive ${ph({ sponsorName: sponsor.name })}?`} confirmLabel={t`Archive sponsor`}
      message={t`The sponsor leaves the list and the public sponsor wall. Its perks, money and history are kept, and you can restore it from "Include archived".`}
      onCancel={() => setConfirmArchive(false)} onConfirm={() => { setConfirmArchive(false); archive.mutate(); }} />
    {archive.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(archive.error)}</p> : null}
    {canRecord ? <ImageUploader endpoint={sponsorApi.logoEndpoint(makerspaceId, sponsor.id)} currentUrl={sponsor.logo_url || null}
      label={t`Logo (public, on the sponsor wall)`} fit="contain" onChanged={refresh} /> : null}
    <SponsorPerks makerspaceId={makerspaceId} sponsorId={sponsor.id} canRecord={canRecord} />
    <SponsorCharges makerspaceId={makerspaceId} sponsorId={sponsor.id} canRecord={canRecord} moneyOn={moneyOn} />
    <SponsorEventLinks makerspaceId={makerspaceId} sponsorId={sponsor.id} canRecord={canRecord} />
  </div></DetailDrawer>;
}

function SponsorsList({ makerspaceId, canRecord, moneyOn }: { makerspaceId: number; canRecord: boolean; moneyOn: boolean }) {
  const [archived, setArchived] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const [editing, setEditing] = useState<Sponsor | "new" | null>(null);
  const sponsors = useQuery({ queryKey: sponsorKeys.list(makerspaceId, archived), queryFn: () => sponsorApi.list(makerspaceId, archived) });
  const tiers = useQuery({ queryKey: sponsorKeys.tiers(makerspaceId), queryFn: () => sponsorApi.tiers(makerspaceId) });
  const open = sponsors.data?.find(row => row.id === openId);
  return <div className="grid gap-4">
    <div className="flex flex-wrap items-center gap-3">
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={archived}
        onChange={event => setArchived(event.target.checked)} />{t`Include archived`}</label>
      {canRecord ? <button type="button" className="desk-button ml-auto" onClick={() => setEditing("new")}>{t`Add a sponsor`}</button> : null}
    </div>
    {sponsors.isLoading ? <LogoLoader label={t`Loading sponsors…`} size={48} className="min-h-16 py-3" /> : null}
    {sponsors.error ? <ErrorBlock error={new Error(fundraisingError(sponsors.error))} resource={t`Sponsors`}
      onRetry={isRetryable(sponsors.error) ? () => void sponsors.refetch() : undefined} /> : null}
    {sponsors.data && !sponsors.data.length ? <EmptyState message={t`No sponsors yet.`} /> : null}
    {sponsors.data?.map(row => <ListRow key={row.id} title={row.name} onClick={() => setOpenId(row.id)}
      identity={row.logo_url ? { kind: "image", src: row.logo_url } : { kind: "avatar", name: row.name, seed: String(row.id) }}
      meta={[row.tier_name, row.ends_on ? t`Until ${ph({ endsOn: formatDate(`${row.ends_on}T00:00:00`) })}` : ""].filter(Boolean).join(" · ")}
      right={<div className="flex flex-wrap gap-2">{row.perks_open ? <StatusPill label={t`${ph({ perksOpen: row.perks_open })} perks open`} tone="warn" /> : null}
        {row.archived_at ? <StatusPill label={t`Archived`} tone="neutral" /> : null}</div>} />)}
    {open ? <SponsorDrawer makerspaceId={makerspaceId} sponsor={open} canRecord={canRecord} moneyOn={moneyOn} onClose={() => setOpenId(null)}
      onEdit={() => setEditing(open)} /> : null}
    {editing ? <SponsorForm makerspaceId={makerspaceId} sponsor={editing === "new" ? undefined : editing} tiers={tiers.data ?? []}
      onClose={() => setEditing(null)} /> : null}
  </div>;
}

/** Sponsors (`finance.sponsors`): sponsors, perk checklists, sponsorship money, event links and tiers. */
export function SponsorsSection({ makerspaceId, canRecordPayment, moneyOn = true }: {
  makerspaceId: number; canRecordPayment: boolean;
  /** #184 G10: `charges.enabled` and `charges.donations`; off, no sponsor money can be recorded. */
  moneyOn?: boolean;
}) {
  const [tab, setTab] = useState("sponsors");
  return <section className="grid gap-4" aria-label={t`Sponsors`}>
    <Tabs tabs={[{ key: "sponsors", label: t`Sponsors` }, { key: "tiers", label: t`Tiers and perks` }]} activeKey={tab}
      label={t`Sponsor sections`} onChange={setTab}>
    {tab === "sponsors" ? <SponsorsList makerspaceId={makerspaceId} canRecord={canRecordPayment} moneyOn={moneyOn} />
      : <TiersEditor makerspaceId={makerspaceId} canRecord={canRecordPayment} />}</Tabs>
  </section>;
}
