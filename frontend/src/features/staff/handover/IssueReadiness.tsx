import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { staffRequest } from "../../../lib/api";
import { issueBlockText } from "./issueBlockText";
import type { IssueReadiness as IssueReadinessAnswer } from "../../../generated/api";

/** Asked once for the request staff opened: why it cannot be handed out now, before they fetch from the shelf.
 *  It blocks nothing here; the issue call checks everything again. */
export function IssueReadiness({ requestId }: { requestId: number }) {
  const readiness = useQuery({
    queryKey: ["issue-readiness", requestId],
    queryFn: () => staffRequest<IssueReadinessAnswer>(`/admin/requests/${requestId}/issue`),
    staleTime: 0,
  });
  // A cached answer from an earlier opening must not read as "nothing blocks this" while it is asked again, nor while
  // the question waits for a connection.
  if (readiness.isPending || readiness.fetchStatus !== "idle") return <LiveStatus>{t`Checking whether this can be handed out…`}</LiveStatus>;
  if (readiness.isError) return <p role="alert" className="text-sm text-danger">
    {t`Couldn't check whether this can be handed out. The issue step still checks it.`}{" "}
    <button type="button" className="desk-button-ghost" onClick={() => void readiness.refetch()}>{t`Check again`}</button>
  </p>;
  const reason = readiness.data?.issue_blocked_reason;
  return reason ? <p role="alert" className="break-words text-sm text-danger">{issueBlockText(reason)}</p> : null;
}
