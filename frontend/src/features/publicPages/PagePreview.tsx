import { t } from "@lingui/core/macro";
import { useState, type CSSProperties } from "react";
import { PageImage } from "./PageImage";
import { PublicPageSections } from "./PublicPageSections";
import { usePageBranding } from "./usePageBranding";
import type { PreviewProjection } from "./pageTypes";
import { SocialCardPreview } from "./SocialCardPreview";

// The console's own dark neutral layers (index.css `:root.dark`), scoped to the preview box only.
const DARK_NEUTRALS = {
  "--color-bg": "0 0 0", "--color-surface": "11 11 11", "--color-panel": "20 20 20", "--color-hover": "28 28 28",
  "--color-line": "44 44 44", "--color-outline": "120 120 120", "--color-ink": "255 244 232", "--color-muted": "172 172 172",
} as CSSProperties;

/** A region, rather than another page layout, keeps preview landmarks out of the console shell. */
export function PagePreview({ page }: { page: PreviewProjection }) {
  const [dark, setDark] = useState(false);
  const [phone, setPhone] = useState(false);
  const branding = usePageBranding(page.presentation.resolved_theme, page.presentation.accent_choice, dark ? "dark" : "light");
  const style = { ...branding, ...(dark ? DARK_NEUTRALS : {}), ...(phone ? { maxWidth: 390 } : {}) } as CSSProperties;
  const image = (url: string, alt: string) => <PageImage url={url} alt={alt} token={page.publication_token} privatePreview />;
  return <div className="grid min-w-0 gap-3">
    <div role="group" aria-label={t`Preview options`} className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" aria-pressed={dark} onClick={() => setDark(value => !value)}>{dark ? t`Preview in light mode` : t`Preview in dark mode`}</button>
      <button type="button" className="desk-button" aria-pressed={phone} onClick={() => setPhone(value => !value)}>{phone ? t`Preview on desktop` : t`Preview on a phone`}</button>
    </div>
    <div role="region" aria-label={t`Validated draft preview`} style={style} data-preview-theme={dark ? "dark" : "light"} data-preview-width={phone ? "phone" : "desktop"}
      className="mx-auto grid w-full min-w-0 gap-5 rounded-xl border border-dashed border-line bg-bg p-5 text-ink">
      <p className="eyebrow">{t`Draft preview · not published`}</p><h3 className="title-panel">{page.title}</h3><p className="text-muted">{page.description}</p>
      {page.cover ? image(page.cover.url, page.cover.alt) : null}
      <PublicPageSections sections={page.sections} image={image} />
      <SocialCardPreview title={page.title} description={page.description} url={page.canonical_url} image={page.cover ? image(page.cover.url, page.cover.alt) : undefined} />
    </div>
  </div>;
}
