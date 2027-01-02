import { formatDate } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { EmptyState } from "../../components/ui/EmptyState";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ActionControl, ErrorBlock, Field, StatusPill } from "../../components/ui";
import { DetailLayout } from "../../components/layouts/DetailLayout";
import {
  cancelTerm,
  listPlans,
  listTerms,
  membershipPlanKeys,
  planErrorText,
  planIntervalLabel,
  startTerm,
} from "./membershipPlansApi";
import { useStaffChargesOn } from "./useStaffChargesOn";
import { formatMoney } from "./paymentsApi";
import { MemberLifecycleDetails } from "./membershipLifecycle/MemberLifecycleDetails";
import { StaffIncludedHours } from "./memberActivity/StaffIncludedHours";
import { StaffMemberPause } from "../community/pause/StaffMemberPause";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { RenewalCreditReviewForm } from "./RenewalCreditReview";

/** Mount with `key={membershipId}`; the plan choice is per dialog, not per panel. */
const termStatusLabel = (status: string) => ({ active: t`Active`, expired: t`Expired`, cancelled: t`Cancelled` } as Record<string, string>)[status] ?? status;
const termKindLabel = (kind: string) => ({ new: t`New`, renewal: t`Renewal`, reinstatement: t`Reinstatement` } as Record<string, string>)[kind] ?? kind;

export function MemberTermsDialog({
  makerspaceId,
  membershipId,
  memberName,
  onClose,
  features = [],
  userId,
}: {
  makerspaceId: number;
  membershipId: number;
  memberName: string;
  onClose: () => void;
  features?: string[];
  /** C26: the member's user id, for the included-hours line; omitted, the line is not shown. */
  userId?: number;
}) {
  const client = useQueryClient();
  const terms = useQuery({ queryKey: membershipPlanKeys.terms(membershipId), queryFn: () => listTerms(membershipId) });
  const plans = useQuery({ queryKey: membershipPlanKeys.plans(makerspaceId), queryFn: () => listPlans(makerspaceId) });
  const chargesOn = useStaffChargesOn("membership", makerspaceId); // #184: no prices while membership is free
  const activePlans = plans.data?.filter((plan) => plan.is_active) ?? [];
  const [planId, setPlanId] = useState<number | null>(null);
  const selectedPlan = activePlans.find(plan => plan.id === planId)?.id ?? null;
  const refresh = () => {
    client.invalidateQueries({ queryKey: membershipPlanKeys.terms(membershipId) });
    // Starting a term raises the plan's charge, so the roster's payment summary changes too.
    client.invalidateQueries({ queryKey: ["members", makerspaceId] });
    client.invalidateQueries({ queryKey: ["payments", makerspaceId] });
    // A new or cancelled term changes the included-hours pools.
    client.invalidateQueries({ queryKey: ["included-hours", makerspaceId] });
  };
  const start = useMutation({
    mutationFn: () => startTerm(membershipId, selectedPlan!),
    onSuccess: refresh,
  });
  const cancel = useMutation({ mutationFn: (termId: number) => cancelTerm(termId), onSuccess: refresh });
  const error = start.error ?? cancel.error;

  return (
    <DetailLayout presentation="drawer"
      open
      onClose={onClose}
      title={t`Membership terms for ${memberName}`}
      state={{ status: terms.isLoading ? "loading" : terms.isError ? "error" : "ready", error: isRetryable(terms.error) ? (t`Couldn't load terms. Try again.`) : (terms.error instanceof Error ? terms.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(terms.error) ? () => { void terms.refetch(); } : undefined }}
      footer={{ secondary: [{ label: t`Close`, onClick: onClose }] }} main={<>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (selectedPlan) start.mutate();
        }}
      >
        <Field label={t`Plan`} className="min-w-48 flex-1">
          <select
            className="desk-input"
            value={selectedPlan ?? ""}
            disabled={!activePlans.length}
            onChange={(event) => setPlanId(Number(event.target.value))}
          >
            <option value="">{plans.isLoading ? t`Loading plans…` : activePlans.length || !plans.data ? t`Choose a plan` : t`No active plans`}</option>
            {activePlans.map((plan) => (
              <option key={plan.id} value={plan.id}>
                {plan.name} · {planIntervalLabel(plan)}{chargesOn ? ` · ${formatMoney(plan.amount, plan.currency)}` : ""}
              </option>
            ))}
          </select>
        </Field>
        <button className="desk-button-primary" type="submit" disabled={!selectedPlan || start.isPending}>
          {start.isPending ? <><BoxArt size={16} mono />{t`Starting…`}</> : t`Start term`}
        </button>
      </form>
      {!plans.data && plans.error ? <ErrorBlock error={plans.error} resource={t`the membership plans`} onRetry={() => void plans.refetch()} /> : null}
      {terms.isLoading ? <LogoLoader label={t`Loading terms…`} size={48} className="min-h-16 py-3" /> : null}
      {terms.data?.length === 0 ? <EmptyState message={t`No terms yet.`} /> : null}
      {terms.data?.length ? (
        <ul className="mt-3 divide-y divide-line text-sm">
          {terms.data.map((term) => (
            <li key={term.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div>
                <p className="font-semibold text-ink">{term.plan_name}</p>
                <p className="text-xs text-muted">
                  {formatDate(term.starts_at)} – {term.is_lifetime ? t`lifetime` : formatDate(term.ends_at)}
                  {term.kind ? ` · ${termKindLabel(term.kind)}` : ""}{chargesOn && term.price != null ? ` · ${formatMoney(term.price, term.currency || "usd")}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <StatusPill tone={term.status === "active" ? "success" : term.status === "expired" ? "neutral" : "warn"} label={termStatusLabel(term.status)} />
                {term.status === "active" ? (
                  <ActionControl action={{ label: t`Cancel term`, tone: "danger", disabled: cancel.isPending,
                    confirm: { title: t`Cancel this term?`, message: t`The membership term ends now and no renewal is raised from it. Charges already recorded stay. Start a new term to undo this.`, confirmLabel: t`Cancel term` },
                    onClick: () => cancel.mutate(term.id) }} />
                ) : null}
              </div>
              {term.renewal_credit_review ? <RenewalCreditReviewForm termId={term.id}
                review={term.renewal_credit_review} onResolved={refresh} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {terms.isError ? <p className="mt-3 text-sm text-danger" role="alert">{planErrorText(terms.error, t`Could not load terms.`)}</p> : null}
      {error ? <p className="mt-3 text-sm text-danger" role="alert">{planErrorText(error, t`Could not update the term.`)}</p> : null}
      {userId ? <StaffIncludedHours className="mt-4" makerspaceId={makerspaceId} userId={userId} /> : null}
      <StaffMemberPause makerspaceId={makerspaceId} membershipId={membershipId} features={features} />
      <MemberLifecycleDetails membershipId={membershipId} makerspaceId={makerspaceId} features={features} />
    </>} />
  );
}
