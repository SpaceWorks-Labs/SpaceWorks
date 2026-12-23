import { formatDateTime } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { formatEventDateTime } from "../formatEventDateTime";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../../components/layouts";
import { LayoutFrame } from "../../../components/layouts/LayoutFrame";
import { ErrorText } from "../../../components/ui";
import { getAccessToken, refreshAccessToken, StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { useChargesOn } from "../../../lib/charges";
import { formatPrice } from "../../../lib/money";
import { useTenantPath } from "../../../lib/tenant";
import { MemberAuthPanel } from "../../members/MemberAuthPanel";
import { useMemberSpace } from "./MemberOrdersPage";
import { buySeriesPass, listSeriesPasses, safeCheckoutUrl, type PassType } from "./ticketingMemberApi";

function errorMessage(error: unknown) {
  if (error instanceof StructuredApiError) return error.detail ?? error.message;
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}

/** Release 2 L6 (X41): buy one pass that covers every upcoming public occurrence of a series. */
export function MemberSeriesPassPage() {
  const { seriesId = "" } = useParams();
  const space = useMemberSpace();
  const tenantPath = useTenantPath(space.makerspaceSlug);
  const chargesOn = useChargesOn("events", space.makerspaceSlug); // #184: a free events domain shows no pass price
  const navigate = useNavigate();
  const [restoring, setRestoring] = useState(!getAccessToken());
  // eslint-disable-next-line react-hooks/exhaustive-deps -- restoring is read only as its mount-time value: one token restore per mount, and re-running after setRestoring(false) would refresh the token again
  useEffect(() => { if (restoring) refreshAccessToken().finally(() => setRestoring(false)); }, []);
  const id = /^\d+$/.test(seriesId) ? Number(seriesId) : 0;
  const passes = useQuery({ queryKey: ["member-series-passes", space.makerspaceId, id], retry: false,
    enabled: !restoring && Boolean(space.makerspaceId && id), queryFn: () => listSeriesPasses(space.makerspaceId, id) });
  const [choice, setChoice] = useState(0);
  const operations = useRef(new Map<string, string>());
  const buy = useMutation({ mutationFn: (passTypeId: number) => {
      const scope = `${space.makerspaceId}:${id}:${passTypeId}`;
      const key = operations.current.get(scope) ?? crypto.randomUUID();
      operations.current.set(scope, key);
      return buySeriesPass(space.makerspaceId, id, passTypeId, key);
    },
    onSuccess: result => {
      const checkout = safeCheckoutUrl(result.checkout_url);
      if (checkout) window.location.assign(checkout);
      else navigate(tenantPath(`member/orders/${result.order.id}`));
    } });
  const error = passes.error;
  // The central portal's /member/series/:id/passes has no selected space: say where passes are sold.
  if (!space.loading && !space.makerspaceSlug) return <LayoutFrame standalone width="narrow">
    <p role="alert">{t`Buy series passes from a makerspace's events page.`}</p></LayoutFrame>;
  if (error instanceof StructuredApiError && error.status === 401) {
    return <MemberAuthPanel makerspaceSlug={space.makerspaceSlug} onAuthenticated={() => { void passes.refetch(); }} />;
  }
  const offSale = (error instanceof StructuredApiError && [400, 404].includes(error.status)) || !id;
  const rows: PassType[] = (passes.data ?? []).filter(row => row.is_active);
  const selected = choice || rows[0]?.id || 0;
  // Persona F1: say which dates the pass buys before the member pays (every pass of a series covers the same dates).
  const covered = rows.find(row => row.id === selected)?.covered_dates ?? [];
  return <CenteredCardLayout width={480} eyebrow={t`Series pass`} title={t`Buy a series pass`}
    state={restoring || space.loading || passes.isLoading ? { status: "loading" } : { status: "ready" }}
    body={offSale || (!error && passes.data && !rows.length) ? t`Passes for this series are not on sale.`
      : t`One pass gives you a place at every upcoming public date of this series.`}
    content={<div className="grid gap-3">
      {error && !offSale ? <ErrorText message={errorMessage(error)} onRetry={isRetryable(error) ? () => { void passes.refetch(); } : undefined} /> : null}
      {/* A scoped route whose space failed to load: its error, Retry only for an outage (decision 588). */}
      {space.error ? <ErrorText message={errorMessage(space.error)} onRetry={isRetryable(space.error) ? () => { void space.refetch(); } : undefined} /> : null}
      {rows.length ? <fieldset className="grid gap-2" disabled={buy.isPending || buy.isSuccess}><legend className="mb-1 text-sm font-semibold text-ink">{t`Choose a pass`}</legend>
        {rows.map(row => <label key={row.id} className="flex min-h-11 items-start gap-3 rounded-card border border-line p-3 text-sm text-ink">
          <input type="radio" name="pass" value={row.id} checked={selected === row.id} onChange={() => setChoice(row.id)} />
          <span className="grid gap-0.5"><span className="font-semibold">{row.name}</span>
            <span className="text-muted">{chargesOn && Number(row.amount) ? formatPrice(row.amount, row.currency) : t`Free`}</span>
            {row.sales_end_at ? <span className="text-muted">{t`On sale until ${ph({ dateTime: formatDateTime(row.sales_end_at) })}`}</span> : null}</span>
        </label>)}
      </fieldset> : null}
      {covered.length ? <section className="grid gap-1 text-sm text-ink" aria-labelledby="pass-covered-dates">
        <h2 id="pass-covered-dates" className="font-semibold">{plural(ph({ coveredCount: covered.length }), { one: "Covers # date", other: "Covers # dates" })}</h2>
        <ul className="grid gap-0.5 text-muted">{covered.map(row => <li key={row.starts_at}><time dateTime={row.starts_at}>{formatEventDateTime(row.starts_at, row.timezone_name)}</time></li>)}</ul>
      </section> : null}
      {buy.error ? <ErrorText message={errorMessage(buy.error)} /> : null}
    </div>}
    primary={{ label: t`Buy this pass`, pending: buy.isPending, pendingLabel: t`Working…`, onClick: () => buy.mutate(selected),
      disabled: !selected || buy.isSuccess, disabledReason: !selected ? t`Choose a pass first.` : undefined }}
    escape={{ label: t`All events`, href: tenantPath("events") }} />;
}
