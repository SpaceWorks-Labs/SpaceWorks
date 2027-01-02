import { ph, t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { RestrictedMarkdown } from "../../components/RestrictedMarkdown";
import { formatLocale } from "../../lib/format";
import { safePublicLink } from "./PublicCollectionCards";
import type { ExtraPublicSection, PublicPageSection } from "./pageTypes";

export const EXTRA_TYPES = ["hero", "live_counts", "card_showcase", "timeline", "image_text", "downloads", "video"] as const;
export const isExtra = (section: PublicPageSection): section is ExtraPublicSection => (EXTRA_TYPES as readonly string[]).includes(section.type);

/** Defence in depth: the server already normalises, and the edge CSP allows only these two hosts. */
export function safeEmbed(value: string) {
  try {
    const url = new URL(value);
    const ok = url.protocol === "https:" && !url.username && !url.password && !url.port
      && ((url.hostname === "www.youtube-nocookie.com" && /^\/embed\/[A-Za-z0-9_-]{11}$/.test(url.pathname))
        || (url.hostname === "player.vimeo.com" && /^\/video\/\d{1,12}$/.test(url.pathname) && url.search === "?dnt=1"));
    return ok ? url.href : null;
  } catch { return null; }
}

const metricLabels = { members: t`Active members`, items_available: t`Items available`, events_this_month: t`Events this month` };

export function isEmptyExtra(section: ExtraPublicSection) {
  if (section.type === "hero") return true; // rendered in the page header, never as a body section
  if (section.type === "live_counts") return !section.payload.metrics.length;
  if (section.type === "video") return !safeEmbed(section.payload.embed_url);
  if (section.type === "card_showcase") return !section.payload.items.length;
  if (section.type === "downloads") return !section.payload.entries.length;
  return false;
}

/** Bodies of the decision 960 sections. Images arrive as projected URLs and go through `image`. */
export function ExtraContent({ section, image }: { section: ExtraPublicSection; image: (url: string, alt: string) => ReactNode }) {
  switch (section.type) {
    case "live_counts": return <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">{section.payload.metrics.map(metric => <div key={metric.key} className="rounded-xl border border-line bg-panel p-4">
      <dt className="text-sm text-muted">{metricLabels[metric.key]}</dt>
      <dd className="text-2xl font-semibold tabular-nums">{metric.suppressed || metric.value === null ? t`Fewer than 5` : metric.value.toLocaleString(formatLocale())}</dd></div>)}</dl>;
    case "card_showcase": return <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{section.payload.items.map((item, index) => <li key={index} className="grid content-start gap-2 rounded-xl border border-line bg-panel p-4">
      {item.url ? image(item.url, item.alt) : null}{item.name ? <h3 className="title-section">{item.name}</h3> : null}{item.caption ? <p className="text-sm text-muted">{item.caption}</p> : null}</li>)}</ul>;
    case "timeline": return <ol className="grid gap-4 border-l-2 border-line pl-5">{section.payload.entries.map(entry => <li key={entry.id} className="grid gap-1">
      {entry.when ? <p className="text-sm font-semibold text-brand-ink">{entry.when}</p> : null}<h3 className="title-section">{entry.heading}</h3>{entry.body ? <p className="whitespace-pre-wrap text-muted">{entry.body}</p> : null}</li>)}</ol>;
    case "image_text": return <div className="grid items-start gap-5 sm:grid-cols-2">
      {section.payload.image?.url ? <div className={section.payload.image_side === "right" ? "sm:order-2" : ""}>{image(section.payload.image.url, section.payload.image.alt)}</div> : null}
      <div className="min-w-0"><RestrictedMarkdown text={section.payload.markdown} /></div></div>;
    case "downloads": return <ul className="grid gap-3 sm:grid-cols-2">{section.payload.entries.map(entry => <li key={entry.id} className="grid gap-2 rounded-xl border border-line bg-panel p-4">
      <h3 className="title-section">{entry.label}</h3>
      {entry.kind === "asset" ? image(entry.url, entry.label) : safePublicLink(entry.url) ? <a className="desk-button justify-self-start" href={entry.url} rel="noopener noreferrer nofollow" target="_blank">{t`Open ${ph({ label: entry.label })}`}</a> : null}</li>)}</ul>;
    case "video": {
      const src = safeEmbed(section.payload.embed_url);
      return src ? <div className="aspect-video w-full overflow-hidden rounded-xl border border-line"><iframe src={src} title={section.payload.title || t`Video`} className="h-full w-full" loading="lazy" allowFullScreen
        sandbox="allow-scripts allow-same-origin allow-presentation" referrerPolicy="strict-origin-when-cross-origin" allow="fullscreen; picture-in-picture" /></div> : null;
    }
    default: return null;
  }
}
