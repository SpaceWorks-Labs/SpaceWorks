import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PublicLayout } from "../../components/layouts";
import { ThemeToggle } from "../../components/ThemeToggle";
import { EmptyState, ErrorText, ListRow, PagePager } from "../../components/ui";
import { publicV1Request } from "../../lib/api";
import type { Paginated } from "../../lib/usePaginatedQuery";
import { LICENSE_URL } from "../inventory/PublicPageChrome";
import { LogoLoader } from "../../components/LogoLoader";
import { SearchField } from "../../components/ui/SearchField";
import { isRetryable } from "../../lib/api/errors";
import { useUrlListState } from "../../lib/useUrlListState";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { WokuPose } from "../../components/delight/WokuPose";

type Results = Paginated<{ title: string; description: string; url: string; location: string; makerspace_name: string }>;
const field = "grid min-w-0 flex-1 basis-40 gap-1 text-sm font-semibold sm:flex-none";

/** The deployment's resource directory: the sibling of Discover events, on the same public layout. */
export function BookingDiscoverPage() {
  // screens-07 F18: the search lives in the address, so Back restores it and the link can be shared.
  const { values, page, setPage, replacePage, update } = useUrlListState({ q: "", kind: "", location: "", page: "1" });
  const filters = { q: values.q, kind: values.kind, location: values.location };
  const [draft, setDraft] = useState(filters);
  const address = JSON.stringify(filters);
  const [shown, setShown] = useState(address);
  if (shown !== address) { setShown(address); setDraft(filters); } // Back or Forward changed the search
  const query = useQuery({ queryKey: ["booking-discover", filters, page], staleTime: 0,
    queryFn: () => publicV1Request<Results>(`/discover/bookings/?${new URLSearchParams(Object.fromEntries(Object.entries({ ...filters, page: String(page) }).filter(([, value]) => value)))}`),
  });
  useStepBackPage(query, page, replacePage);
  return <PublicLayout makerspace={{ name: "Space Works", slug: "", homeHref: "/" }}
    nav={[{ label: t`Home`, href: "/" }, { label: t`Discover events`, href: "/discover" }]}
    headerAction={{ label: t`Sign in`, href: "/member" }} liveStatus={<ThemeToggle />}
    header={{ eyebrow: t`Directory`, title: t`Discover resources`, subtitle: t`Rooms and benches from makerspaces on this deployment that opted into its directory.` }}
    // The filters stay on screen through loading and errors, so a search can be corrected in place.
    state={{ status: "ready" }}
    footer={{ credit: t`Powered by Space Works`, links: [{ label: t`About`, href: "/about" }, { label: t`License`, href: LICENSE_URL, external: true }, { label: t`Staff sign-in`, href: "/admin" }] }}>
    <div className="grid gap-5">
      <form aria-label={t`Find resources`} className="desk-panel flex flex-wrap items-end gap-3 p-4" onSubmit={(e) => { e.preventDefault(); update(draft); }}>
        <label className={`${field} basis-full sm:basis-64 sm:flex-1`}>{t`Search resources`}<SearchField className="desk-input w-full" maxLength={200} value={draft.q} onChange={(e) => setDraft({ ...draft, q: e.target.value })} /></label>
        <label className={field}>{t`Kind`}<select className="desk-input w-full" value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })}><option value="">{t`All resources`}</option><option value="dev_room">{t`Development room`}</option><option value="meeting">{t`Meeting room`}</option><option value="bench">{t`Bench`}</option><option value="other">{t`Other`}</option><option value="machine">{t`Machine time`}</option></select></label>
        <label className={field}>{t`Location`}<input className="desk-input w-full" maxLength={255} value={draft.location} onChange={(e) => setDraft({ ...draft, location: e.target.value })} /></label>
        <button type="submit" className="desk-button-primary w-full sm:w-auto">{t`Search`}</button>
      </form>
      {query.isLoading ? <LogoLoader label={t`Loading resources`} size={48} className="min-h-20 py-3" /> : null}
      {query.error ? <ErrorText message={isRetryable(query.error) ? (t`Unable to discover resources.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`)} onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} /> : null}
      {!query.error && query.data ? <section aria-labelledby="discover-resources-results" className="grid gap-3">
        <h2 id="discover-resources-results" className="title-panel">{plural(ph({ count: query.data.count }), { one: "# resource", other: "# resources" })}</h2>
        {query.data.results.map((row) => <ListRow key={row.url} href={row.url} title={row.title}
          identity={{ kind: "icon", icon: "Calendar", tone: "info" }}
          meta={<><span>{[row.makerspace_name, row.location].filter(Boolean).join(" · ")}</span>
            {row.description ? <span className="mt-1 block line-clamp-2">{row.description}</span> : null}</>} />)}
        {!query.data.count ? <EmptyState mascot={<WokuPose pose={filters.q || filters.kind || filters.location ? "lost-page" : "nothing-here"} />} message={t`No bookable rooms or machines match. Try another search, place or kind.`} /> : null}
        <PagePager page={page} setPage={setPage} count={query.data.count} next={query.data.next} />
      </section> : null}
    </div>
  </PublicLayout>;
}
