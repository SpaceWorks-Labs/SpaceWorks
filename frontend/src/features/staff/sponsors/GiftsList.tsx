import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { EmptyState, ErrorBlock, ListRow } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { formatMoney } from "../../../lib/money";
import { DeskGiftForm } from "./DeskGiftForm";
import { GiftActions } from "./GiftActions";
import { GIFT_STATUS, SOURCE_LABELS, donationStaffApi, donationStaffKeys, type StaffCampaign } from "./staffDonationsApi";
import { fundraisingError } from "./staffSponsorsApi";
import { LogoLoader } from "../../../components/LogoLoader";

/** Every gift in the space, newest first: received, waiting and cancelled, with desk recording and a CSV export. */
export function GiftsList({ makerspaceId, campaigns, canRecord, taxOn, moneyOn = true }: {
  makerspaceId: number; campaigns: StaffCampaign[]; canRecord: boolean; taxOn: boolean;
  /** #184 G10: `charges.enabled` and `charges.donations`; off, no new gift can be recorded (`charges_off`). */
  moneyOn?: boolean;
}) {
  const [status, setStatus] = useState("");
  const [campaign, setCampaign] = useState("");
  const [recording, setRecording] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const filters = new URLSearchParams({ ...(status ? { status } : {}), ...(campaign ? { campaign } : {}),
    ...(from ? { from } : {}), ...(to ? { to } : {}) }).toString();
  const gifts = useQuery({ queryKey: donationStaffKeys.gifts(makerspaceId, filters),
    queryFn: () => donationStaffApi.gifts(makerspaceId, filters) });
  const exportCsv = useMutation({ mutationFn: () => donationStaffApi.exportCsv(makerspaceId, filters) });
  return <div className="grid gap-4">
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Status`}<select className="desk-input" value={status}
        onChange={event => setStatus(event.target.value)}><option value="">{t`All`}</option>
        {Object.entries(GIFT_STATUS).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}</select></label>
      {campaigns.length ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Campaign`}<select className="desk-input"
        value={campaign} onChange={event => setCampaign(event.target.value)}><option value="">{t`All`}</option>
        {campaigns.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label> : null}
      <label className="grid gap-1 text-sm font-semibold text-ink">{t({ id: "fundraising.gifts.from", message: "From date" })}
        <input type="date" className="desk-input" value={from} max={to || undefined} onChange={event => setFrom(event.target.value)} /></label>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t({ id: "fundraising.gifts.to", message: "To date" })}
        <input type="date" className="desk-input" value={to} min={from || undefined} onChange={event => setTo(event.target.value)} /></label>
      <div className="ml-auto flex flex-wrap gap-2">
        <button type="button" className="desk-button-ghost" disabled={exportCsv.isPending}
          onClick={() => exportCsv.mutate()}>{exportCsv.isPending ? t`Preparing CSV…` : t`Download CSV`}</button>
        {canRecord && moneyOn ? <button type="button" className="desk-button" onClick={() => setRecording(true)}>{t`Record a gift`}</button> : null}
      </div>
    </div>
    {canRecord && !moneyOn ? <p className="rounded-lg border border-line bg-panel p-3 text-sm text-muted">
      {t`This space is not recording donation money right now, so a gift cannot be recorded here. Gifts already listed keep their receipts. A Space Manager turns on charges for donations under Features.`}</p> : null}
    {exportCsv.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(exportCsv.error)}</p> : null}
    {gifts.isLoading ? <LogoLoader label={t`Loading gifts…`} size={48} className="min-h-16 py-3" /> : null}
    {gifts.error ? <ErrorBlock error={new Error(fundraisingError(gifts.error))} resource={t`Gifts`}
      onRetry={isRetryable(gifts.error) ? () => void gifts.refetch() : undefined} /> : null}
    {gifts.data && !gifts.data.length ? <EmptyState message={t`No gifts yet. Share your donation page, or record one received in person.`} /> : null}
    {gifts.data?.map(gift => <ListRow key={gift.id} title={t`${ph({ giftAmount: formatMoney(gift.amount, gift.currency) })} · ${ph({ donorName: gift.donor_name || t`Anonymous` })}`}
      identity={{ kind: "date", date: gift.paid_at ?? gift.created_at }}
      meta={[Number(gift.returned_amount) > 0 ? t({ id: "fundraising.gift.returned",
        message: `Returned ${ph({ returned: formatMoney(gift.returned_amount!, gift.currency) })}` }) : "",
        gift.awaiting_confirmation ? t({ id: "fundraising.gift.awaiting", message: "Waiting for a second person to confirm" }) : "",
        SOURCE_LABELS[gift.source], gift.campaign_name, gift.is_guest ? t`Guest` : "",
        gift.recognize_publicly ? t`Named on the campaign page` : "",
        gift.wants_tax_receipt ? (gift.donor_pan_masked ? t`Tax receipt asked · PAN ${ph({ donorPanMasked: gift.donor_pan_masked })}` : t`Tax receipt asked`) : ""]
        .filter(Boolean).join(" · ")}
      right={<GiftActions makerspaceId={makerspaceId} gift={gift} canRecord={canRecord} taxOn={taxOn} />} />)}
    {recording ? <DeskGiftForm makerspaceId={makerspaceId} campaigns={campaigns} taxOn={taxOn} onClose={() => setRecording(false)} /> : null}
  </div>;
}
