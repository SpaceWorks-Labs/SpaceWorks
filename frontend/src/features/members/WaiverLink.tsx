import { t } from "@lingui/core/macro";

import { RouteLink } from "../../components/ui/RouteLink";
import { refusalCode } from "../../lib/eligibilityCopy";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";

/** After "Accept the space's current waiver": the way to it. Nothing for any other refusal. */
export function WaiverLink({ error, slug }: { error: unknown; slug: string }) {
  const mode = useOptionalTenant()?.mode ?? "central";
  if (refusalCode(error) !== "waiver_acceptance_required") return null;
  return <RouteLink className="desk-button justify-self-start" href={`${tenantPath(mode, slug, "member")}#current-waiver`}>{t`Read the waiver`}</RouteLink>;
}
