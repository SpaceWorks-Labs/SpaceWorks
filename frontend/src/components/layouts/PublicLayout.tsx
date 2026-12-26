import { t } from "@lingui/core/macro";
import { useContext, useSyncExternalStore, type ReactElement, type ReactNode } from "react";
import { SkipLink } from "../SkipLink";
import { AnimatedLogoMark } from "../brand/AnimatedLogoMark";
import { RouteLink } from "../ui/RouteLink";
import { ActionControl, PageHeader } from "../ui";
import { PublicHeader } from "./PublicHeader";
import type { Action, PageHeaderProps } from "../ui";
import { browserIdentity, subscribeBrowserIdentity } from "../../lib/telemetry/sessionFence";
import { ContentTarget, LayoutFrame, PublicQueryState, QueryContent } from "./LayoutFrame";
import { PublicActionCard, type PublicActionCardProps } from "./PublicActionCard";
import type { PublicDetailLayoutProps } from "./PublicDetailLayout";
import type { LayoutProps } from "./types";

// A chrome-only public wrapper delegates its one h1 and state display to its detail child.
// A hero (the landing and About brand fields) replaces the page header: it holds the one h1 and renders
// outside the query state, so it never waits on data.
type PublicBody = { header: PageHeaderProps; hero?: never; children: ReactNode; aside?: PublicActionCardProps }
  | { hero: ReactNode; header?: never; children: ReactNode; aside?: PublicActionCardProps }
  | { header?: never; hero?: never; children: ReactElement<PublicDetailLayoutProps>; aside?: never };
export type PublicLayoutProps = Omit<LayoutProps, "width"> & PublicBody & {
  makerspace: { name: string; logo?: string; slug: string; homeHref?: string };
  nav: { label: string; href: string }[];
  headerAction?: Action;
  liveStatus?: ReactNode;
  width?: "default" | "wide" | "narrow";
  breadcrumb?: { label: string; href?: string }[];
  footer: { credit?: string; links: Action[] };
  chrome?: "bar" | "canvas" | "none";
};
/** A browser with a sign-in cookie is not offered "Sign in", also not after a reload (screens-08-r5 F1). The member area asks the server. */
function useAccountAction(action: Action): Action {
  const identity = useSyncExternalStore(subscribeBrowserIdentity, browserIdentity, () => "unknown" as const);
  return identity === "auth_present" && action.href && /(^|\/)member$/.test(action.href) ? { ...action, label: t`Your account` } : action;
}
export function PublicLayout({ makerspace, nav, headerAction, liveStatus, width = "default", breadcrumb, aside, children,
  footer, header, hero, chrome, standalone = true, state, isEmpty, empty }: PublicLayoutProps) {
  const nested = useContext(ContentTarget);
  const account = useAccountAction(headerAction ?? { label: t`Sign in`, href: `/m/${makerspace.slug}/member` });
  const content = <div className={aside ? "sw-public-columns" : "min-w-0"}>
    <div className="min-w-0">{children}</div>{aside ? <PublicActionCard {...aside} /> : null}
  </div>;
  return <div className={`min-h-dvh bg-bg text-ink ${aside ? "pb-[calc(7rem+env(safe-area-inset-bottom))] md:pb-0" : ""}`}>
    {standalone && !nested ? <SkipLink /> : null}
    <PublicHeader makerspace={makerspace} nav={nav} liveStatus={liveStatus} chrome={chrome} account={account} />
    <LayoutFrame standalone={standalone} skipLink={false} width={width} className={width === "narrow" ? "sw-public-narrow" : ""}>
      {breadcrumb?.length ? <nav aria-label={t`Breadcrumb`} className="mb-6 flex flex-wrap items-center gap-2 text-sm">
        {breadcrumb.map((crumb, index) => <span key={`${crumb.label}-${index}`} className="flex items-center gap-2">
          {index ? <span aria-hidden="true">/</span> : null}{crumb.href ? <ActionControl action={{ label: crumb.label, href: crumb.href }} />
            : <span aria-current="page">{crumb.label}</span>}
        </span>)}
      </nav> : null}
      {header || hero ? <>{hero ?? <PageHeader {...header!} />}<QueryContent state={state} isEmpty={isEmpty} empty={empty}>{content}</QueryContent></>
        : <PublicQueryState.Provider value={{ state, isEmpty, empty }}>{content}</PublicQueryState.Provider>}
    </LayoutFrame>
    <footer className="border-t border-line">
      <div className="sw-layout sw-public-chrome flex flex-wrap items-center justify-between gap-4">
        <RouteLink href="/" className="inline-flex items-center gap-2 rounded-control text-sm text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
          <AnimatedLogoMark variant="symbol" size={48} decorative /><span>{footer.credit ?? t`Powered by Space Works`}</span>
        </RouteLink>
        <nav aria-label={t`Footer`} className="flex min-w-0 flex-wrap gap-2">{footer.links.map(link => <ActionControl key={link.label} action={link} className="max-w-full [overflow-wrap:anywhere]" />)}</nav>
      </div>
    </footer>
  </div>;
}
