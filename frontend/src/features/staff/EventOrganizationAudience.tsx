import { t } from "@lingui/core/macro";
import { Callout, Card } from "../../components/ui";
import type { StaffEvent } from "./eventsApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function EventOrganizationAudience({ event, pending = false, onReconfigure }: {
  event: Pick<StaffEvent, "registration_audience" | "participating_organizations" | "organization_admission_blocked">;
  pending?: boolean; onReconfigure?: () => void;
}) {
  if (event.registration_audience !== "participating_organizations") return null;
  const names = event.participating_organizations?.map((row) => row.name) ?? [];
  return <Card>
    <section aria-labelledby="event-organization-audience" className="grid gap-3">
      <h2 id="event-organization-audience" className="title-panel">{t`Participating organizations`}</h2>
      <p className="text-sm font-semibold text-ink">{names.length ? names.join(", ") : t`No usable participating organizations.`}</p>
      <p className="text-sm text-muted">{t`The selected organizations, the event organizers and the venue owner make up this audience. Active organization members and members of their owned makerspaces qualify. Manager and affiliate links do not qualify. Being in the audience gives an organization no say over the event.`}</p>
      {event.organization_admission_blocked ? <>
        <LiveStatus as="div"><Callout size="inline" tone="warn" lead={t`Audience blocked.`}
          body={t`This imported audience is blocked until staff review the local organizations and ownership.`} /></LiveStatus>
        {onReconfigure ? <button type="button" className="desk-button justify-self-start" disabled={pending} onClick={onReconfigure}>{t`Confirm local audience`}</button> : null}
      </> : null}
    </section>
  </Card>;
}
