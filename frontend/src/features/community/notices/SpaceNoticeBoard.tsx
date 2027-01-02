import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { noticeKeys, noticeMemberApi } from "./api";
import { SpaceNoticeList } from "./SpaceNoticeList";

/** The member's space notices (decision 980). Renders nothing when there are none or the board is off (404). */
export function SpaceNoticeBoard({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: noticeKeys.member(makerspaceId), queryFn: () => noticeMemberApi.list(makerspaceId), retry: false });
  const dismiss = useMutation({
    mutationFn: (noticeId: number) => noticeMemberApi.dismiss(makerspaceId, noticeId),
    onSuccess: () => client.invalidateQueries({ queryKey: noticeKeys.member(makerspaceId) }),
  });
  if (query.error && isRetryable(query.error)) return <QueryErrors queries={[query]} />;
  if (query.isError || !query.data?.length) return null;
  return <section aria-labelledby="space-notices-title" className="desk-panel grid gap-3 p-5">
    <h2 id="space-notices-title" className="title-panel">{t`Notices from the space`}</h2>
    <SpaceNoticeList label={t`Space notices`} notices={query.data} imageKey={`member-${makerspaceId}`}
      loadImage={(notice) => noticeMemberApi.image(makerspaceId, notice.id)} dismissing={dismiss.isPending} onDismiss={(notice) => dismiss.mutate(notice.id)} />
    {dismiss.error ? <ErrorText message={guestErrorText(dismiss.error)}
      onRetry={isRetryable(dismiss.error) && dismiss.variables !== undefined ? () => dismiss.mutate(dismiss.variables!) : undefined} /> : null}
  </section>;
}
