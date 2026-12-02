import { t } from "@lingui/core/macro";
import { PageImage } from "./PageImage";
import type { PublicPageProjection } from "./pageTypes";
import { ActionControl, type Action } from "../../components/ui";
import { safePublicLink } from "./PublicCollectionCards";

/** The page's own hero section, when its owner added one. Pages that never did render exactly as before. */
function heroSection(page: PublicPageProjection) {
  const found = page.sections.find(section => section.type === "hero" && section.enabled !== false);
  return found && found.type === "hero" ? found.payload : null;
}

export function PublicPageHero({ page, slug, actions = [], bannerUrl }: { page: PublicPageProjection; slug?: string; actions?: Action[]; bannerUrl?: string | null }) {
  const hero = heroSection(page);
  const cta = hero?.cta_label && safePublicLink(hero.cta_url) ? { label: hero.cta_label, href: hero.cta_url } : null;
  return <header className="mb-8 grid min-w-0 gap-5">
    {bannerUrl ? <img src={bannerUrl} alt="" className="h-40 w-full rounded-2xl border border-line object-cover sm:h-56" /> : page.cover ? <PageImage url={page.cover.url} alt={page.cover.alt} slug={slug} token={page.publication_token} /> : null}
    <div className="rounded-xl border border-line bg-panel p-5 md:p-8">
      <p className="eyebrow mb-3">{page.kind === "makerspace" ? t`Makerspace` : t`Organization`}</p>
      <h1 className="title-page break-words">{page.title}</h1>
      {hero?.headline ? <p className="title-panel mt-3 max-w-3xl break-words">{hero.headline}</p> : null}
      {hero?.subheadline || page.description ? <p className="mt-3 max-w-3xl whitespace-pre-wrap text-muted">{hero?.subheadline || page.description}</p> : null}
      {cta ? <a className="desk-button-primary mt-5 inline-flex" href={cta.href} rel="noopener noreferrer">{cta.label}</a> : null}
      {actions.length ? <nav aria-label={t`Quick actions`} className="mt-5 flex flex-wrap gap-2">{actions.map((action, index) => <ActionControl key={action.label} action={action} primary={index === 0} />)}</nav> : null}
    </div>
  </header>;
}
