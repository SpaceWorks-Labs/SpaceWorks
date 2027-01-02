import { ph, t } from "@lingui/core/macro";
import { useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { memberRequest, StructuredApiError } from '../../../lib/api';
import { useChargesOn } from '../../../lib/charges';
import { formatPrice } from '../../../lib/money';
import { useTenant, useTenantPath } from '../../../lib/tenant';
import { ErrorBlock, ErrorText } from '../../../components/ui';
import { isRetryable } from '../../../lib/api/errors';
import type { ProgrammeChargeRead, ProgrammeChargesRead } from '../../../generated/api';
import { submissionKey, teamBase } from './api';
import type { SubmissionScope } from './types';
import { useTenantBootstrap } from '../../inventory/usePublicInventory';
import { PayNextStep } from '../../payments/PayNextStep';
import { safeCheckoutUrl } from '../ticketing/ticketingMemberApi';

const PAID = ['paid_online', 'paid_offline', 'waived'];

/** The project's entry fee and the team's leader-paid charge (L21b). A draft stays a draft until both are settled. */
export function ProgrammeCharges({ scope, isLeader }: { scope: SubmissionScope; isLeader: boolean }) {
  const client = useQueryClient(); const key = [...submissionKey(scope), 'charges'];
  const tenant = useTenant();
  const slug = useParams().slug ?? tenant.slug ?? '';
  const path = useTenantPath(slug);
  const bootstrap = useTenantBootstrap(slug, tenant.mode === 'central' && Boolean(slug));
  const online = (tenant.mode === 'single' ? tenant.bootstrap : bootstrap.data)?.modules?.includes('payments');
  // Unknown is not "desk only": without the space's modules nobody can say how to pay.
  const waysUnknown = !bootstrap.data && bootstrap.error && isRetryable(bootstrap.error);
  const [offline, setOffline] = useState<number[]>([]);
  const query = useQuery({ queryKey: key, retry: false, gcTime: 0, queryFn: () => memberRequest<ProgrammeChargesRead>(`${teamBase(scope)}charges/`) });
  const raise = useMutation({ onSuccess: () => client.invalidateQueries({ queryKey: key }),
    mutationFn: () => memberRequest<ProgrammeChargeRead>(`${teamBase(scope)}charges/entry-fee/`, { method: 'POST' }) });
  const pay = useMutation({ mutationFn: (id: number) => memberRequest<{ checkout_url: string }>(`/member/makerspaces/${scope.makerspaceId}/payments/${id}/checkout`, { method: 'POST' }),
    onError: (error, id) => {
      if (error instanceof StructuredApiError && ['module_disabled', 'online_payments_off', 'payments_unavailable'].includes(error.code ?? '')) {
        setOffline(ids => [...ids, id]);
      }
    },
    onSuccess: (data, id) => {
      const checkout = safeCheckoutUrl(data.checkout_url);
      if (checkout) window.location.assign(checkout);
      else setOffline(ids => [...ids, id]);
    } });
  const data = query.data;
  // #184: with event charges off nothing is owed, so the fees section never shows.
  const chargesOn = useChargesOn('events', slug);
  if (!chargesOn || !data || (!data.entry_fee.required && !data.team_charge.required)) return query.error ? <ErrorBlock error={query.error} /> : null;
  const row = (label: string, charge: ProgrammeChargeRead, action?: ReactNode) => charge.required ? <li className="grid gap-1">
    <span className="font-semibold">{label}: {formatPrice(charge.amount, charge.currency)}</span>
    <span className="text-sm text-muted">{PAID.includes(charge.status) ? t`Settled.` : charge.status === 'not_raised' ? t`Not charged yet.` : t`Waiting for payment.`}</span>
    {beforeStage(charge) > 1 ? <span className="text-sm text-muted">{t`Due before you submit stage ${ph({ beforeStage: beforeStage(charge) })}; earlier stages are free.`}</span> : null}
    {!PAID.includes(charge.status) ? action : null}</li> : null;
  const payAction = (id: number, label: string) => online && !offline.includes(id)
    ? <button type="button" className="desk-button min-h-11 justify-self-start" disabled={pay.isPending}
        onClick={() => pay.mutate(id)}>{label}</button>
    : waysUnknown ? null : <PayNextStep paymentsHref={path('member/payments')} deskOnly />;
  return <section className="grid gap-3 rounded-xl border border-line p-4" aria-label={t`Fees for this project`}>
    <h3 className="font-semibold">{t`Fees`}</h3>
    <p className="text-sm text-muted">{t`Your project stays a draft until these are paid or waived. You can also pay at the desk.`}</p>
    <ul className="grid gap-3">
      {row(t`Entry fee`, data.entry_fee, data.entry_fee.payment_id
        ? payAction(data.entry_fee.payment_id, t`Pay entry fee online`)
        : isLeader ? <button type="button" className="desk-button min-h-11 justify-self-start" disabled={raise.isPending} onClick={() => raise.mutate()}>{t`Request the entry fee`}</button>
          : <span className="text-sm">{t`Your team leader pays the entry fee.`}</span>)}
      {row(t`Team registration (paid once by the leader)`, data.team_charge, data.team_charge.payment_id && isLeader
        ? payAction(data.team_charge.payment_id, t`Pay team registration online`)
        : <span className="text-sm">{t`The team is charged once it is confirmed.`}</span>)}
    </ul>
    {waysUnknown ? <ErrorText resource={t`the ways to pay`} onRetry={() => void bootstrap.refetch()} /> : null}
    <ErrorBlock error={query.error || raise.error || pay.error} />
  </section>;
}

/** S17: the entry fee is due from this stage position on (hand-typed until the client is regenerated). */
function beforeStage(charge: ProgrammeChargeRead) {
  return Number((charge as ProgrammeChargeRead & { before_stage?: number | null }).before_stage ?? 1);
}
