import { t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorBlock, Pagination } from "../../components/ui";
import { PublicEventCards, PublicSpaceCards } from "../publicPages/PublicPageSections";
import { usePublicOrganizationEvents, usePublicOrganizationSpaces } from "./publicOrganizationsApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

export function OrganizationPublicSpaces({ slug, token }: { slug: string; token?: string }) {
  const [page, setPage] = useState(1);
  const query = usePublicOrganizationSpaces(slug, page, true, token);
  useStepBackPage(query, page, setPage);
  return <div className="grid gap-4">
    {query.isLoading ? <LogoLoader label={t`Loading linked makerspaces…`} size={48} className="min-h-16 py-3" /> : query.error ? <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} /> : query.data ? <>
      <PublicSpaceCards rows={query.data.results} /><Pagination page={page} pageSize={24} count={query.data.count} totalPages={Math.ceil(query.data.count / 24)} onChange={setPage} />
    </> : null}
  </div>;
}
export function OrganizationPublicEventPeriod({ slug, token, period }: { slug: string; token?: string; period: "upcoming" | "past" }) {
  const [page, setPage] = useState(1);
  const query = usePublicOrganizationEvents(slug, page, period, true, token);
  useStepBackPage(query, page, setPage);
  return <section className="grid gap-4" aria-label={period === "past" ? t`Past event archive` : t`Upcoming organization events`}>
    <h3 className="title-section">{period === "past" ? t`Past event archive` : t`Upcoming events`}</h3>
    {query.isLoading ? <LogoLoader label={period === "past" ? t`Loading past events…` : t`Loading upcoming events…`} size={48} className="min-h-16 py-3" /> : query.error ? <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} /> : query.data ? <>
      <PublicEventCards rows={query.data.results} past={period === "past"} />
      <Pagination page={page} pageSize={24} count={query.data.count} totalPages={Math.ceil(query.data.count / 24)} onChange={setPage} />
    </> : null}
  </section>;
}
export function OrganizationPublicEvents({ slug, token }: { slug: string; token?: string }) {
  return <div className="grid gap-8"><OrganizationPublicEventPeriod slug={slug} token={token} period="upcoming" /><OrganizationPublicEventPeriod slug={slug} token={token} period="past" /></div>;
}
