import { t } from "@lingui/core/macro";

import { getAccessToken } from "../../lib/api";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import type { TenantBootstrap } from "../../lib/api";
import { ReportProblem } from "./ReportProblem";

/**
 * "Report a problem" on the public page of an item or a machine (decision 2267). The server keeps the rule about who
 * may report: a borrower or booker, or an active member for a machine. Without member accounts that person proves
 * their email address; elsewhere they sign in and come back to this page.
 */
export function PublicReportProblem({ slug, bootstrap, subject }: {
  slug: string; bootstrap?: Pick<TenantBootstrap, "features" | "modules" | "makerspace"> | null; subject: { product_id: number } | { machine_id: number };
}) {
  const mode = useOptionalTenant()?.mode ?? "central";
  const machine = "machine_id" in subject;
  if (!bootstrap?.features.includes(machine ? "machines.issue_reporting" : "inventory.issue_reporting")) return null;
  const source = { makerspace_slug: slug, ...subject };
  if (bootstrap.makerspace.request_access === "contact") {
    // A guest is known to a machine only through a booking of it.
    if (machine && !bootstrap.modules.includes("bookings")) return null;
    return <ReportProblem source={source} guestSlug={slug} />;
  }
  if (getAccessToken("person")) return <ReportProblem source={source} />;
  const back = window.location.pathname + window.location.search;
  return <a className="desk-button-ghost min-h-11 w-fit" href={`${tenantPath(mode, slug, "member")}?next=${encodeURIComponent(back)}`}>{t`Sign in to report a problem`}</a>;
}
