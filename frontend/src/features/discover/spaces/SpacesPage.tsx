import { plural, t } from "@lingui/core/macro";
import { useMemo } from "react";
import { BrandFacets } from "../../../components/BrandFacets";
import { HubFooter } from "../../hub/HubFooter";
import { HubHeader } from "../../hub/HubHeader";
import "../../hub/hub.css";
import { useHostingConfig } from "../../hosting/hostingApi";
import { usePublicMakerspaces } from "../../inventory/usePublicInventory";
import { SpacesDirectory } from "./SpacesDirectory";
import { placesOf } from "./spacesFilter";
import { isRetryable } from "../../../lib/api/errors";

function SpacesHero({ total, places }: { total?: number; places: number }) {
  // Two counts in one message with named parts, not joined in English (line-web-02-r2 F7, P2-F21).
  const spaces = total ? plural(total, { one: "# makerspace", other: "# makerspaces" }) : null;
  const placeCount = plural(places, { one: "# place", other: "# places" });
  const summary = spaces && places > 1 ? t`${spaces} · ${placeCount}` : spaces;
  return <section aria-labelledby="spaces-title" className="sw-field-teal sw-spaces-hero">
    <div className="sw-spaces-hero-copy">
      <h1 id="spaces-title" className="sw-spaces-hero-title">{t`Find a makerspace near you`}</h1>
      <p className="sw-hero-lede">{t`Community workshops, labs and makerspaces: what each one offers and what's on next.`}</p>
      <p className="min-h-5 text-sm font-semibold tabular-nums">{summary}</p>
    </div>
    <BrandFacets size="md" className="sw-spaces-hero-facets" />
  </section>;
}

/** `/spaces`: every public makerspace on this deployment, as a searchable, filterable, paged directory (decision 275). */
export function SpacesPage() {
  const query = usePublicMakerspaces();
  const hosting = useHostingConfig().data === true;
  const places = useMemo(() => placesOf(query.data ?? []).length, [query.data]);
  return <div className="sw-hub"><a href="#hub-main" className="skip-link">{t`Skip to content`}</a><HubHeader />
    <main id="hub-main" tabIndex={-1} className="sw-layout sw-layout-wide py-8 outline-none md:py-12">
    <SpacesHero total={query.data?.length} places={places} />
    <SpacesDirectory spaces={query.data} loading={query.isLoading} error={query.isError} retrying={query.isFetching}
      onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} hosting={hosting} />
  </main><HubFooter /></div>;
}
