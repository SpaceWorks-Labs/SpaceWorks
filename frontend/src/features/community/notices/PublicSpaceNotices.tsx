import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { ErrorBlock } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { noticeKeys, publicNoticeImage, publicNotices } from "./api";
import { SpaceNoticeList } from "./SpaceNoticeList";

/**
 * Notices the space posted for everyone, on its public page (decision 980). Renders nothing when there are none or the
 * board is off (a refusal answers the same way again). An outage shows a small Retry beside the rest of the page, which
 * never waits on it (decision 588).
 */
export function PublicSpaceNotices({ slug }: { slug: string }) {
  const query = useQuery({ queryKey: noticeKeys.public(slug), queryFn: () => publicNotices(slug), enabled: Boolean(slug),
    retry: false, staleTime: 60_000 });
  if (query.error && isRetryable(query.error)) return <ErrorBlock error={query.error} onRetry={() => { void query.refetch(); }} />;
  if (!query.data?.length) return null;
  return <section aria-labelledby="public-notices-title" className="grid gap-3">
    <h2 id="public-notices-title" className="title-page">{t`Notices`}</h2>
    <SpaceNoticeList label={t`Space notices`} notices={query.data} imageKey={`public-${slug}`}
      loadImage={(notice) => publicNoticeImage(slug, notice.id)} />
  </section>;
}
