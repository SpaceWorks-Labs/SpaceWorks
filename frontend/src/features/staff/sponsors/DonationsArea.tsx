import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { EmptyState, ErrorBlock, Pagination, ProgressBar, Tabs } from "../../../components/ui";
import type { RefundCaseListResponse } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { capabilityOn } from "../../../lib/features";
import { formatMoney } from "../../../lib/money";
import { staffChargesOn } from "../useStaffChargesOn";
import { useRoutedSubTab } from "../useRoutedSubTab";
import { CampaignsEditor } from "./CampaignsEditor";
import { DonationSettingsForm } from "./DonationSettingsForm";
import { DonorsList } from "./DonorsList";
import { GiftsList } from "./GiftsList";
import { PledgesList } from "./PledgesList";
import { SponsorsSection } from "./SponsorsSection";
import { campaignStatus, donationStaffApi, donationStaffKeys, type StaffCampaign } from "./staffDonationsApi";
import { UnitLimitNote, useUnitLimited } from "../units/unitLimit";
import { LogoLoader } from "../../../components/LogoLoader";
import { RefundCaseRow } from "../refunds/RefundCaseRow";
import { RefundDecisionDialog } from "../refunds/RefundDecisionDialog";
import { CASE_STATUS_TABS, type RefundCase } from "../refunds/refundsApi";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

type Space = { id: number; slug?: string; name?: string; enabled_modules?: string[]; enabled_features?: string[] };

/** Filter on the server before pagination; subject authority still governs every decision. */
function FundraisingRefunds({ makerspaceId, canDecide }: { makerspaceId: number; canDecide: boolean }) {
  const [status, setStatus] = useState("open");
  const [page, setPage] = useState(1);
  const [deciding, setDeciding] = useState<RefundCase | null>(null);
  const cases = useQuery({ queryKey: ["refund-cases", makerspaceId, "donations", status, page],
    queryFn: () => {
      const query = new URLSearchParams({ area: "donations", page: String(page) });
      if (status) query.set("status", status);
      return staffRequest<RefundCaseListResponse>(`/admin/makerspace/${makerspaceId}/refund-cases?${query}`);
    } });
  useStepBackPage(cases, page, setPage);
  return <section className="grid gap-3" aria-label={t`Refunds`}>
    <Tabs tabs={CASE_STATUS_TABS.map(([key, label]) => ({ key: key || "all", label }))}
      activeKey={status || "all"} label={t`Refunds`}
      onChange={key => { setStatus(key === "all" ? "" : key); setPage(1); }} />
    {cases.isLoading ? <LogoLoader size={48} /> : null}
    {cases.error ? <ErrorBlock error={cases.error} resource={t`Refunds`} onRetry={isRetryable(cases.error) ? () => void cases.refetch() : undefined} /> : null}
    {cases.data?.count === 0 ? <EmptyState message={t`No refunds in this view yet.`} /> : null}
    {(cases.data?.results ?? []).filter(row => row.area === "donations"
      && ["donation", "sponsorship"].includes(row.payment.subject_type)).map(row =>
      <RefundCaseRow key={row.id} row={row}
        onOpen={canDecide && ["open", "approval_failed"].includes(row.status) ? () => setDeciding(row) : undefined} />)}
    <Pagination page={page} totalPages={Math.ceil((cases.data?.count ?? 0) / 24)} onChange={setPage}
      count={cases.data?.count ?? 0} pageSize={24} disabled={cases.isFetching} />
    {deciding ? <RefundDecisionDialog key={deciding.id} makerspaceId={makerspaceId}
      refundCase={deciding} onClose={() => setDeciding(null)} /> : null}
  </section>;
}

function CampaignProgress({ campaigns }: { campaigns: StaffCampaign[] }) {
  const open = campaigns.filter(row => campaignStatus(row) === "open");
  if (!open.length) return <EmptyState message={t`No open campaigns. Gifts go to the space in general.`} />;
  return <ul className="grid gap-3">{open.map(row => {
    const raised = Number(row.raised_amount ?? 0);
    const goal = Number(row.goal_amount ?? 0);
    return <li key={row.id} className="grid gap-1 rounded-md border border-line p-3">
      <span className="font-semibold text-ink">{row.name}</span>
      {goal > 0 ? <ProgressBar value={Math.min(raised / goal, 1)} label={t`${ph({ name: row.name })}: ${ph({ raisedPercent: Math.round((raised / goal) * 100) })} percent of the goal raised`} /> : null}
      <span className="text-sm text-muted tabular-nums">{goal > 0
        ? t`${ph({ raisedAmount: formatMoney(row.raised_amount ?? "0", row.currency) })} of ${ph({ goalAmount: formatMoney(row.goal_amount ?? "0", row.currency) })}`
        : t`${ph({ raisedAmount: formatMoney(row.raised_amount ?? "0", row.currency) })} raised`}</span>
    </li>;
  })}</ul>;
}

/**
 * Decision 242(m): the one Donations area. The Space Manager runs it, and may hand it to the
 * Fundraising role; finance staff read it. Gifts, campaigns, pledges, donors, sponsors and the
 * non-profit profile. Money here never shows in an area manager's Finance views.
 */
export function DonationsArea({ makerspace, actions, isSuperadmin = false }: {
  makerspace: Space; actions: readonly string[]; isSuperadmin?: boolean;
}) {
  const has = (action: string) => isSuperadmin || actions.includes(action);
  const canRecord = has("manage_donations") || has("record_payment");
  const canEditProfile = isSuperadmin || has("manage_makerspace");
  const taxOn = capabilityOn(makerspace, "finance.tax_exempt_receipts");
  // Gifts, donors, pledges and tax receipts belong to no unit, so a role limited to one
  // reads sponsors only, and changes none of them (2242, 2252).
  const donationsSwitch = capabilityOn(makerspace, "finance.donations");
  const sponsorsOn = capabilityOn(makerspace, "finance.sponsors");
  const unitLimited = useUnitLimited(makerspace.id, donationsSwitch || sponsorsOn);
  const donationsOn = donationsSwitch && !unitLimited;
  // #184 G10: gifts and sponsor money are recorded only while `charges.enabled` and `charges.donations` are on.
  const moneyOn = staffChargesOn(makerspace, "donations");
  const campaigns = useQuery({ queryKey: donationStaffKeys.campaigns(makerspace.id),
    queryFn: () => donationStaffApi.campaigns(makerspace.id), enabled: donationsOn });
  const sections = [
    ...(donationsOn ? [{ key: "overview", label: t`Overview` }, { key: "gifts", label: t`Gifts` },
      { key: "campaigns", label: t`Campaigns` }] : []),
    ...(donationsOn && capabilityOn(makerspace, "finance.recurring_donations") ? [{ key: "pledges", label: t`Pledges` }] : []),
    ...(donationsOn ? [{ key: "donors", label: t`Donors` }] : []),
    ...(sponsorsOn ? [{ key: "sponsors", label: t`Sponsors` }] : []),
    ...(donationsOn ? [{ key: "refunds", label: t`Refunds` }] : []),
    ...(donationsOn && canEditProfile ? [{ key: "profile", label: t`Non-profit and receipts` }] : []),
  ];
  const route = useRoutedSubTab();
  const active = sections.some(section => section.key === route.segment) ? route.segment : sections[0]?.key;
  const rows = campaigns.data ?? [];
  const needsCampaigns = active === "overview" || active === "gifts" || active === "campaigns";
  return <section className="grid min-w-0 gap-4" aria-labelledby="donations-heading">
    <header className="grid gap-1">
      <h2 id="donations-heading" className="title-page">{t`Fundraising`}</h2>
      <p className="text-sm text-muted">{t`Campaigns, gifts, regular givers, sponsors and receipts. Nothing here moves money by itself.`}</p>
    </header>
    {unitLimited ? <UnitLimitNote /> : null}
    {!sections.length && !unitLimited ? <p className="rounded-lg border border-line bg-panel p-4 text-sm text-muted">
      {t`Donations are switched off for this space. A Space Manager turns them on under Features.`}</p> : null}
    {sections.length ? <Tabs tabs={sections} activeKey={active ?? ""} label={t`Donation sections`} onChange={route.select} /> : null}
    {needsCampaigns && campaigns.error ? <ErrorBlock error={campaigns.error} resource={t`campaigns`} onRetry={isRetryable(campaigns.error) ? () => void campaigns.refetch() : undefined} /> : null}
    {needsCampaigns && campaigns.isLoading ? <LogoLoader size={48} className="min-h-16 py-3" /> : null}
    {active === "overview" && campaigns.isSuccess ? <CampaignProgress campaigns={rows} /> : null}
    {active === "gifts" && !campaigns.error ? <GiftsList makerspaceId={makerspace.id} campaigns={rows} canRecord={canRecord} taxOn={taxOn} moneyOn={moneyOn} /> : null}
    {active === "campaigns" && campaigns.isSuccess ? <CampaignsEditor makerspaceId={makerspace.id} makerspaceSlug={makerspace.slug} campaigns={rows} canRecord={canRecord} /> : null}
    {active === "pledges" ? <PledgesList makerspaceId={makerspace.id} canRecord={canRecord} /> : null}
    {active === "donors" ? <DonorsList makerspaceId={makerspace.id} /> : null}
    {active === "sponsors" ? <SponsorsSection makerspaceId={makerspace.id} canRecordPayment={canRecord && !unitLimited} moneyOn={moneyOn} /> : null}
    {active === "refunds" ? <FundraisingRefunds makerspaceId={makerspace.id} canDecide={canRecord} /> : null}
    {active === "profile" ? <DonationSettingsForm makerspaceId={makerspace.id} taxOn={taxOn} canEdit={canEditProfile} /> : null}
  </section>;
}
