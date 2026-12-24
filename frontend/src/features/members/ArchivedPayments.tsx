import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PublicLayout, CenteredCardLayout } from "../../components/layouts";
import { EmptyState, ErrorBlock, ErrorText, PagePager, StatusPill } from "../../components/ui";

import type { ArchivedPaymentSummary } from "../../generated/api";
import { StructuredApiError, staffRequest } from "../../lib/api";
import { MemberAuthPanel } from "./MemberAuthPanel";
import { MemberPaymentRows } from "./MemberPayments";
import { usePaymentHistory } from "./usePaymentHistory";
import { MemberCheckoutReturn } from "./MemberCheckoutReturn";
import { memberPaymentErrorText } from "./memberPaymentErrors";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable, isSurfaceOff } from "../../lib/api/errors";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";

const MAKERSPACE_TONES = ["border-accent", "border-brand", "border-success", "border-warn"] as const;

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : t`Unable to load archived payments.`;
}

function ArchivedMakerspacePayments({ summary }: { summary: ArchivedPaymentSummary }) {
  const queryClient = useQueryClient();
  const payments = usePaymentHistory(summary.makerspace.id, ["member", "archived-payments", summary.makerspace.id, "payments"], true, staffRequest);
  const checkout = useMutation({
    mutationFn: (paymentId: number) => staffRequest<{ checkout_url: string }>(
      `/member/makerspaces/${summary.makerspace.id}/payments/${paymentId}/checkout`,
      { method: "POST" },
    ),
    onSuccess: ({ checkout_url }) => {
      void queryClient.invalidateQueries({
        queryKey: ["member", "archived-payments", summary.makerspace.id, "payments"],
      });
      window.location.assign(requireUrl(safeExternalUrl(checkout_url), t`The checkout address is invalid.`));
    },
    // A refusal (rail switched off) re-reads the list so the stale "Generate payment link" goes away.
    onError: () => {
      void queryClient.invalidateQueries({
        queryKey: ["member", "archived-payments", summary.makerspace.id, "payments"],
      });
    },
  });

  return (
    <section className={`desk-panel ${MAKERSPACE_TONES[summary.makerspace.id % MAKERSPACE_TONES.length]} p-5`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 max-w-prose">
          <h2 className="title-panel break-words">{summary.makerspace.name}</h2>
          <p className="mt-1 text-sm text-muted">
            {t`This makerspace is closed. Outstanding charges can still be settled and receipts remain readable here.`}</p>
        </div>
        <StatusPill label={t`${ph({ pendingCount: summary.pending_count })} pending / ${ph({ totalCount: summary.total_count })} total`} tone={summary.pending_count ? "warn" : "neutral"} />
      </div>
      {payments.isLoading ? (
        <LogoLoader label={t`Loading payment history…`} size={48} className="min-h-16 py-3" />
      ) : null}
      <ErrorBlock className="mt-4" error={payments.error} onRetry={() => void payments.refetch()} />
      {!payments.error && payments.data ? (<>
        <MemberPaymentRows
          makerspaceId={summary.makerspace.id}
          payments={payments.data.results}
          offlineClaims
          morePages={Boolean(payments.data?.next || payments.data?.previous)}
          checkoutPaymentId={checkout.isPending ? checkout.variables : undefined}
          onCheckout={(paymentId) => checkout.mutate(paymentId)}
        /><PagePager {...payments.pager} />
      </>
      ) : null}
      {checkout.isError ? (
        <ErrorText message={isSurfaceOff(checkout.error) || (checkout.error instanceof StructuredApiError && checkout.error.status === 404 && (checkout.error.code === "not_found" || !checkout.error.code)) ? checkout.error.message : memberPaymentErrorText(checkout.error)}
          onRetry={!payments.error && isRetryable(checkout.error) && checkout.variables !== undefined ? () => checkout.mutate(checkout.variables!) : undefined} />
      ) : null}
    </section>
  );
}

export function ArchivedPayments() {
  const queryClient = useQueryClient();
  const discovery = useQuery({
    queryKey: ["member", "archived-payments"],
    queryFn: () => staffRequest<ArchivedPaymentSummary[]>("/member/archived-payments"),
    retry: false,
  });
  const unauthenticated = discovery.error instanceof StructuredApiError
    && discovery.error.status === 401;
  // `payments` is a separable app. On a deployment that tombstones it the endpoint is
  // spliced out entirely, so this route must read as absent rather than as a permanent
  // error -- and it cannot ask tenant bootstrap which modules exist, because not depending
  // on bootstrap is the whole reason this route exists. The 404 IS the availability signal.
  const removed = discovery.error instanceof StructuredApiError
    && discovery.error.status === 404;

  if (removed) return <CenteredCardLayout title={t`Page not found`} body={t`This page is unavailable on this deployment.`} primary={{ label: t`Back to Space Works`, href: "/" }} state={{ status: "ready" }} />;

  if (unauthenticated) {
    return (
      <MemberAuthPanel
        onAuthenticated={() => {
          void queryClient.invalidateQueries({
            queryKey: ["member", "archived-payments"],
          });
        }}
      />
    );
  }

  return <PublicLayout state={discovery.isLoading ? { status: "loading" } : discovery.isError ? { status: "error", error: errorMessage(discovery.error), onRetry: isRetryable(discovery.error) ? () => void discovery.refetch() : undefined } : { status: "ready" }}
    makerspace={{ name: "Space Works", slug: "", homeHref: "/" }} nav={[]} headerAction={{ label: t`Member area`, href: "/member" }}
    header={{ title: t`Payments and receipts`, eyebrow: t`Archived makerspaces`, subtitle: t`Closed makerspaces no longer appear in the normal member area. Outstanding charges and past receipts remain available here.`, primary: { label: t`Back to Space Works`, href: "/" } }} footer={{ links: [] }}>
    <div className="grid gap-6"><MemberCheckoutReturn />{discovery.data?.length === 0 ? <EmptyState message={t`No charges outstanding from closed makerspaces.`} /> : discovery.data?.map(summary => <ArchivedMakerspacePayments key={summary.makerspace.id} summary={summary} />)}</div>
  </PublicLayout>;
}
