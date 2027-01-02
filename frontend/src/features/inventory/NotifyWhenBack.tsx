import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Product } from "../../types/inventory";
import { getAccessToken, tenantPublicRequest } from "../../lib/api";
import { ErrorBlock } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { personalRecipientKey } from "../notifications/personalQueryKeys";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function NotifyWhenBack({ slug, productId, availability }: { slug: string; productId: number; availability?: Product["availability"] }) {
  if (!getAccessToken("person") || availability?.label !== "Unavailable") return null;
  return <WatchButton slug={slug} productId={productId} />;
}

function WatchButton({ slug, productId }: { slug: string; productId: number }) {
  const client = useQueryClient();
  const path = `/public/${encodeURIComponent(slug)}/inventory/${productId}/watch/`;
  const key = ["member", "inventory-watch", personalRecipientKey(), slug, productId];
  const watch = useQuery({ queryKey: key, queryFn: () => tenantPublicRequest<{ subscribed: boolean }>(slug, path), retry: false });
  const subscription = useMutation({
    throwOnError: false,
    mutationFn: () => tenantPublicRequest<{ subscribed: boolean }>(slug, path, { method: "POST", body: "{}" }),
    onSuccess: data => { client.setQueryData(key, data); cancel.reset(); },
  });
  const cancel = useMutation({
    throwOnError: false,
    mutationFn: () => tenantPublicRequest(slug, path, { method: "DELETE" }),
    onSuccess: () => { subscription.reset(); client.setQueryData(key, { subscribed: false }); },
  });
  if (watch.error && isRetryable(watch.error)) return <ErrorBlock error={watch.error} onRetry={() => { void watch.refetch(); }} />;
  if (!watch.isSuccess) return null;
  const subscribed = watch.data.subscribed;
  const error = subscription.error ?? cancel.error;
  return <div className="mt-4">
    <button className="desk-button" type="button" disabled={subscription.isPending || cancel.isPending}
      onClick={() => subscribed ? cancel.mutate() : subscription.mutate()}>
      {subscribed ? t`Cancel notification` : subscription.isPending ? t`Saving…` : t`Notify me when back`}
    </button>
    {subscribed ? <LiveStatus className="mt-2 text-sm text-muted">{t`We’ll notify your member account when stock rises.`}</LiveStatus> : null}
    {error ? <p role="alert" className="mt-2 text-sm text-danger">{eligibilityMessage(error) ?? error.message}</p> : null}
  </div>;
}
