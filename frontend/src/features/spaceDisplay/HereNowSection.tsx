import { QueryErrors } from "../../components/ui/QueryErrors";
import { isRetryable } from "../../lib/api/errors";
import { t } from "@lingui/core/macro";
import { PatchMoment } from "../../components/delight/PatchMoment";
import { MakerspaceSection } from "../public/MakerspaceSection";
import { useHereNow, type DisplayPrivacy } from "./api";
import { othersLabel, PersonCard } from "./PersonCard";
import { LiveStatus } from "../../components/ui/LiveStatus";

/**
 * "Here now" on the space's public page (decision 307a/b). The server decides who is named for this
 * viewer; this component only draws it. Hidden entirely when the presence module is off or the
 * request fails, because an absent section is better than a wrong count.
 */
export function HereNowSection({ slug, enabled, privacy, refreshMs }: {
  slug: string; enabled: boolean; privacy?: DisplayPrivacy; refreshMs?: number;
}) {
  const query = useHereNow(slug, enabled, refreshMs);
  if (enabled && query.error && isRetryable(query.error)) return <QueryErrors queries={[query]} />;
  if (!enabled || !query.data) return null;
  const { people, others_count: others, total } = query.data;
  return <MakerspaceSection id="here-now" title={t`Here now`}
    subtitle={total ? (people.length ? t`Makers checked in at the space.` : t`People are checked in right now.`) : undefined}>
    {total === 0
      ? <div className="flex items-center gap-4 rounded-2xl border border-dashed border-line p-5">
        <PatchMoment className="sw-features-patch" />
        <LiveStatus className="text-[15px] text-muted">{t`No one is checked in right now.`}</LiveStatus>
      </div>
      : <div className="grid gap-3">
        {people.length ? <ul aria-label={t`People here now`} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {people.map((card) => <li key={`${card.handle ?? card.display_name}-${card.since}`}><PersonCard card={card} /></li>)}
        </ul> : null}
        {others ? <LiveStatus className="text-sm font-semibold text-ink">{othersLabel(others, people.length > 0)}</LiveStatus> : null}
        {privacy === "profiles" && query.data.audience === "public" && others ? <p className="text-sm text-muted">{t`Sign in to see more of who is here.`}</p> : null}
      </div>}
  </MakerspaceSection>;
}
