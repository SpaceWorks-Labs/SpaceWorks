import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useId, useMemo, useState } from "react";
import { PublicLayout, type PublicLayoutProps } from "../../components/layouts";
import { EmptyState, ErrorText, ListRow } from "../../components/ui";
import { sessionUnknownMessage } from "../../lib/api/errors";
import { RouteLink } from "../../components/ui/RouteLink";
import { HELP_SECTIONS, SECTION_BY_ID } from "./helpSections";
import { indexHelp, searchIndexedHelp } from "./helpSearch";
import type { HelpArticle } from "./helpTypes";
import { SearchField } from "../../components/ui/SearchField";

export type HelpChrome = Pick<PublicLayoutProps, "makerspace" | "nav" | "headerAction" | "liveStatus" | "width" | "footer">;

const LINK = "rounded-control text-accent-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

function SignInNote({ memberHref }: { memberHref: string }) {
  return <p className="rounded-2xl border border-line bg-surface p-4 text-sm text-muted">
    <Trans>Guides for staff roles appear here once you <RouteLink className={`${LINK} font-semibold underline`} href={memberHref}>sign in</RouteLink> with an account that holds one.</Trans>
  </p>;
}

type Props = { chrome: HelpChrome; articles: HelpArticle[]; sectionId: string; loading: boolean; signedIn: boolean;
  /** Set when an outage kept us from learning who is reading. */
  onRetryReader?: () => void;
  memberHref: string; hrefFor: (target: string) => string; spaceName: string | null };

/** The guide's front page (sections and search) or one section's article list. */
export function HelpIndex({ chrome, articles, sectionId, loading, signedIn, onRetryReader, memberHref, hrefFor, spaceName }: Props) {
  const [query, setQuery] = useState("");
  const searchId = useId();
  const index = useMemo(() => indexHelp(articles), [articles]);
  const results = useMemo(() => searchIndexedHelp(index, query), [index, query]);
  const section = sectionId ? SECTION_BY_ID.get(sectionId) : undefined;
  const sections = HELP_SECTIONS.filter(item => (!sectionId || item.id === sectionId) && articles.some(article => article.section === item.id));
  const unknown = Boolean(sectionId) && !section;
  const header = unknown ? { eyebrow: t`Help`, title: t`We couldn't find that section` } : section
    ? { eyebrow: t`Help`, title: section.title, subtitle: section.summary }
    : { eyebrow: spaceName ? t`${spaceName} · Help` : t`Help`, title: t`How can we help?`, subtitle: t`Step-by-step guides for what you can do here.` };
  const searching = query.trim().length > 0;
  const empty = Boolean(sectionId) && !loading && sections.length === 0;

  return <PublicLayout {...chrome} header={header} state={{ status: loading ? "loading" : "ready" }}
    breadcrumb={section ? [{ label: t`Help`, href: hrefFor("") }, { label: section.title }] : undefined}
    isEmpty={empty} empty={unknown ? { message: t`The link may be old or mistyped.`, action: { label: t`Browse the guide`, href: hrefFor("") } }
      : { message: t`There are no articles here for you. Sign in with the right account, or go back to the help front page.`, action: { label: t`Browse the guide`, href: hrefFor("") } }}>
    <div className="grid gap-8">
      <div role="search" className="grid gap-2">
        <label htmlFor={searchId} className="text-sm font-semibold text-ink">{t`Search the guide`}</label>
        <SearchField id={searchId} className="desk-input w-full" value={query} autoComplete="off"
          placeholder={t`Try “return a tool” or “refund”`} onChange={event => setQuery(event.target.value)} />
        <p className="text-sm text-muted" aria-live="polite">{searching ? plural(ph({ count: results.length }), { one: "# article matches", other: "# articles match" }) : ""}</p>
      </div>
      {searching && !results.length ? <EmptyState message={t`No article matches. Try other words, or look through all sections.`}
        action={{ label: t`Show all sections`, onClick: () => setQuery(""), href: section ? hrefFor("") : undefined }} /> : searching ? <ul className="grid gap-3" aria-label={t`Search results`}>
        {results.map(article => <li key={article.id}>
          <ListRow title={article.title} href={hrefFor(article.id)} meta={`${SECTION_BY_ID.get(article.section)?.title ?? ""} · ${article.summary}`} />
        </li>)}
      </ul> : section ? <ul className="grid gap-3">
        {articles.filter(article => article.section === section.id).map(article => <li key={article.id}>
          <ListRow title={article.title} meta={article.summary} href={hrefFor(article.id)} right={<span aria-hidden="true">→</span>} />
        </li>)}
      </ul> : <div className="grid gap-4 md:grid-cols-2">
        {sections.map(item => {
          const own = articles.filter(article => article.section === item.id);
          const count = own.length;
          const { title } = item;
          return <section key={item.id} aria-labelledby={`help-section-${item.id}`} className="grid content-start gap-3 rounded-2xl border border-line bg-panel p-5">
            <h2 id={`help-section-${item.id}`} className="title-section"><RouteLink className={LINK} href={hrefFor(item.id)}>{item.title}</RouteLink></h2>
            <p className="text-sm text-muted">{item.summary}</p>
            <ul className="grid gap-1.5 text-sm">
              {own.slice(0, 6).map(article => <li key={article.id}><RouteLink className={LINK} href={hrefFor(article.id)}>{article.title}</RouteLink></li>)}
            </ul>
            {count > 6 ? <RouteLink className={`${LINK} text-sm font-semibold`} href={hrefFor(item.id)}>{plural(count, { one: `All # ${title} article →`, other: `All # ${title} articles →` })}</RouteLink> : null}
          </section>;
        })}
      </div>}
      {onRetryReader ? <ErrorText message={sessionUnknownMessage()} onRetry={onRetryReader} />
        : !signedIn && !loading ? <SignInNote memberHref={memberHref} /> : null}
    </div>
  </PublicLayout>;
}
