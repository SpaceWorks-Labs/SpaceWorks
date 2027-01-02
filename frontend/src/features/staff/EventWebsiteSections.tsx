import { ph, t } from "@lingui/core/macro";
import type { EventWebsite, WebsiteSection, WebsiteTarget } from "../events/websiteTypes";
import { firstUnusedSlug, sectionKindLabel, sponsorTierLabel, sponsorTiers, websiteAssetUrl } from "../events/websiteTypes";
import { websiteCard, websiteInput, websiteLabel, websiteLegend } from "./eventWebsiteFormStyles";
import { NumberInput } from "../../components/ui/NumberInput";

const kinds: WebsiteSection["kind"][] = ["intro", "logo", "highlight", "speaker", "track", "room", "sponsor", "faq", "resource", "prizes", "judges", "mentors", "project_gallery", "results"];

export function EventWebsiteSections({ page, target, onChange, disabled }: {
  page: EventWebsite; target: WebsiteTarget; onChange: (page: EventWebsite) => void; disabled: boolean;
}) {
  function update(index: number, values: Partial<WebsiteSection>) {
    onChange({ ...page, sections: page.sections.map((section, n) => n === index ? { ...section, ...values } : section) });
  }
  function selectAsset(index: number, id: string) {
    const asset = page.assets?.find((row) => row.id === Number(id));
    update(index, { asset_id: asset?.id ?? null,
      image_url: asset ? websiteAssetUrl(target, asset.id) : null,
      image_alt_text: asset?.alt_text ?? "" });
  }
  return <section aria-label={t`Website sections`} className="grid min-w-0 gap-4">
    <div><h3 className="title-section">{t`Sections`}</h3>
      <p className="mt-1 text-sm text-muted">{t`Markdown supports paragraphs, lists, bold and HTTP links. HTML displays as text. Publish only content intended for everyone.`}</p></div>
    {page.sections.map((row, index) => <fieldset key={index} disabled={disabled} className={`${websiteCard} ${row.visibility === "draft" ? "border-dashed" : ""}`}>
      <legend className={websiteLegend}>{t`Section ${ph({ number: index + 1 })}`}</legend>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className={websiteLabel}>{t`Type`}<select className={websiteInput} value={row.kind} onChange={(e) => update(index, { kind: e.target.value as WebsiteSection["kind"], options: {} })}>{kinds.map((kind) => <option key={kind} value={kind}>{sectionKindLabel(kind)}</option>)}</select></label>
        <label className={websiteLabel}>{t`Slug`}<input className={`${websiteInput} code-text`} required pattern="[a-zA-Z0-9_-]+" maxLength={80} value={row.slug} onChange={(e) => update(index, { slug: e.target.value })} /></label>
        <label className={websiteLabel}>{t`Title`}<input className={websiteInput} required maxLength={200} value={row.title} onChange={(e) => update(index, { title: e.target.value })} /></label>
        <label className={`${websiteLabel} sm:col-span-2`}>{t`Text`}<textarea className={websiteInput} maxLength={10000} rows={4} value={row.body} onChange={(e) => update(index, { body: e.target.value })} /></label>
        <label className={`${websiteLabel} sm:col-span-2`}>{t`Link`}<input className={websiteInput} type="url" pattern="[Hh][Tt][Tt][Pp][Ss]?://.*" maxLength={500} value={row.url} onChange={(e) => update(index, { url: e.target.value })} /></label>
        {row.kind === "speaker" ? <>
          {([['headline', t`Headline`], ['organization', t`Organization`]] as const).map(([key, label]) => <label key={key} className={websiteLabel}>{label}<input className={websiteInput} maxLength={200} value={row[key] ?? ""} onChange={(e) => update(index, { [key]: e.target.value })} /></label>)}
          {([['website_url', t`Website`], ['linkedin_url', t`LinkedIn`], ['x_url', t`X profile`]] as const).map(([key, label]) => <label key={key} className={websiteLabel}>{label}<input className={websiteInput} type="url" pattern="[Hh][Tt][Tt][Pp][Ss]?://.*" maxLength={500} value={row[key] ?? ""} onChange={(e) => update(index, { [key]: e.target.value })} /></label>)}
        </> : null}
        {row.kind === "sponsor" ? <label className={websiteLabel}>{t`Sponsor tier`}<select className={websiteInput} value={row.sponsor_tier ?? "community_partner"} onChange={(e) => update(index, { sponsor_tier: e.target.value as WebsiteSection["sponsor_tier"] })}>{sponsorTiers.map((tier) => <option key={tier} value={tier}>{sponsorTierLabel(tier)}</option>)}</select></label> : null}
        {row.kind === "highlight" ? <label className={websiteLabel}>{t`Icon (text or emoji)`}<input className={websiteInput} maxLength={40} value={row.icon ?? ""} onChange={(e) => update(index, { icon: e.target.value })} /></label> : null}
        <label className={websiteLabel}>{row.kind === "speaker" ? t`Photo` : row.kind === "sponsor" ? t`Sponsor logo` : t`Image`}<select className={websiteInput} value={row.asset_id ?? ""} onChange={(e) => selectAsset(index, e.target.value)}>
          <option value="">{t`No image`}</option>{page.assets?.map((asset) => <option key={asset.id} value={asset.id}>{asset.alt_text}</option>)}
        </select></label>
        {["prizes", "judges", "mentors", "project_gallery", "results"].includes(row.kind) ? <>
          <label className={websiteLabel}>{t`Layout`}<select className={websiteInput} value={row.options?.layout ?? "grid"} onChange={(e) => update(index, { options: { ...row.options, layout: e.target.value as "grid" | "list" } })}><option value="grid">{t`Grid`}</option><option value="list">{t`List`}</option></select></label>
          <label className={websiteLabel}>{t`Maximum items`}<NumberInput className={websiteInput} min={1} max={100} value={row.options?.limit ?? 12} onChange={next => update(index, { options: { ...row.options, limit: next } })} /></label>
        </> : null}
        <label className={websiteLabel}>{t`Visibility`}<select className={websiteInput} value={row.visibility} onChange={(e) => update(index, { visibility: e.target.value as WebsiteSection["visibility"] })}><option value="draft">{t`Draft`}</option><option value="published">{t`Published`}</option></select></label>
      </div>
      <button className="desk-button-danger-outline justify-self-start" type="button" onClick={() => onChange({ ...page, sections: page.sections.filter((_, n) => n !== index) })}>{t`Remove section ${ph({ number: index + 1 })}`}</button>
    </fieldset>)}
    {!page.sections.length ? <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-muted">{t`No sections yet. Add your first section.`}</p> : null}
    <button className="desk-button justify-self-start" type="button" disabled={disabled || page.sections.length >= 100} onClick={() => onChange({ ...page, sections: [...page.sections, {
      kind: "intro", slug: firstUnusedSlug("section", page.sections.map(section => section.slug)), title: "", body: "", url: "", asset_id: null, visibility: "draft", position: page.sections.length,
      headline: "", organization: "", website_url: "", linkedin_url: "", x_url: "", sponsor_tier: "community_partner", icon: "",
    }] })}>{t`Add section`}</button>
  </section>;
}
