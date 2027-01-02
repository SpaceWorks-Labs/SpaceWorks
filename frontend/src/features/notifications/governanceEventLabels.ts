import { t } from "@lingui/core/macro";

export function governanceEventLabel(key: string): string | undefined {
  const alias = key.replace(/^platform\.space_/, "space_control_")
    .replace(/^platform\.(organization_review_|hosting_request_)/, "$1");
  const labels: Record<string, string> = {
    "platform_limit.warning": t`Approaching a platform limit`,
    "platform_limit.reached": t`Platform limit reached`,
    space_control_suspended: t`Space paused`, space_control_unsuspended: t`Space restored`,
    space_control_read_only: t`Space made read-only`, space_control_read_only_lifted: t`Read-only mode ended`,
    organization_review_submitted: t`Organization awaiting review`, organization_review_approved: t`Organization approved`,
    organization_review_declined: t`Organization declined`, organization_review_changes_requested: t`Organization changes requested`,
    organization_review_suspended: t`Organization suspended`, organization_review_reactivated: t`Organization reactivated`,
    hosting_request_new: t`Hosting request awaiting review`, hosting_request_accepted: t`Hosting request accepted`,
    hosting_request_created: t`Hosted workspace ready`, hosting_request_rejected: t`Hosting request declined`,
  };
  return labels[alias];
}
