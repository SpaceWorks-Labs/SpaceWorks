import { ph, t } from "@lingui/core/macro";
import { pageInput, pageLabel } from "./documentDefaults";
import type { PageAsset, PageSection } from "./pageTypes";

type Extra = Extract<PageSection, { type: "hero" | "live_counts" | "card_showcase" | "timeline" | "image_text" | "downloads" | "video" }>;
const row = "grid gap-2 rounded-xl border border-line p-3";

function AssetSelect({ label, value, assets, onChange, allowNone = false }: {
  label: string; value: number | null | undefined; assets: PageAsset[]; onChange: (id: number | null) => void; allowNone?: boolean;
}) {
  return <label className={pageLabel}>{label}<select className={pageInput} required={!allowNone} value={value ?? ""} onChange={e => onChange(e.target.value === "" ? null : Number(e.target.value))}>
    <option value="">{allowNone ? t`No image` : t`Choose an image`}</option>{assets.map(asset => <option key={asset.id} value={asset.id}>{asset.alt_text}</option>)}
  </select></label>;
}

/** Editors for the decision 960 sections. Uploads live in the shared image library below the builder. */
export function ExtraSectionForms({ section, assets, onChange }: { section: Extra; assets: PageAsset[]; onChange: (section: PageSection) => void }) {
  if (section.type === "hero") {
    const p = section.payload;
    const set = (patch: Partial<typeof p>) => onChange({ ...section, payload: { ...p, ...patch } });
    return <div className="grid gap-3">
      <label className={pageLabel}>{t`Headline`}<input className={pageInput} maxLength={200} value={p.headline} onChange={e => set({ headline: e.target.value })} /></label>
      <label className={pageLabel}>{t`Sub-line`}<textarea className={pageInput} rows={2} maxLength={500} value={p.subheadline} onChange={e => set({ subheadline: e.target.value })} /></label>
      <label className={pageLabel}>{t`Button label`}<input className={pageInput} maxLength={80} value={p.cta_label} onChange={e => set({ cta_label: e.target.value })} /></label>
      <label className={pageLabel}>{t`Button HTTPS link`}<input className={pageInput} type="url" pattern="https://.*" maxLength={500} value={p.cta_url} onChange={e => set({ cta_url: e.target.value })} /></label>
      <p className="text-sm text-muted">{t`Shown in the page header. Pages without this section keep their normal header.`}</p>
    </div>;
  }
  if (section.type === "live_counts") {
    const p = section.payload;
    const labels = { show_members: t`Publish the active member count`, show_items_available: t`Publish how many public items are available`, show_events_this_month: t`Publish events this month` };
    return <div className="grid gap-2">{(Object.keys(labels) as (keyof typeof labels)[]).map(key => <label key={key} className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" checked={p[key]} onChange={e => onChange({ ...section, payload: { ...p, [key]: e.target.checked } })} />{labels[key]}</label>)}
    <p className="text-sm text-muted">{t`Totals only, refreshed every few minutes. Any number below 5 is shown as "fewer than 5". No names or per-person details are ever shown.`}</p></div>;
  }
  if (section.type === "card_showcase") {
    const items = section.payload.items;
    const change = (index: number, patch: Partial<typeof items[number]>) => onChange({ ...section, payload: { ...section.payload, items: items.map((item, n) => n === index ? { ...item, ...patch } : item) } });
    return <div className="grid gap-3">
      <p className="text-sm text-muted">{t`Upload a sample image exported from the Card designer preview (it carries sample names, never a real member's card or photo), then choose it here.`}</p>
      {items.map((item, index) => <div key={index} className={row}>
        <AssetSelect label={t`Card image ${ph({ number: index + 1 })}`} value={item.asset_id} assets={assets} onChange={id => change(index, { asset_id: id ?? 0 })} />
        <label className={pageLabel}>{t`Design name`}<input className={pageInput} maxLength={80} value={item.name} onChange={e => change(index, { name: e.target.value })} /></label>
        <label className={pageLabel}>{t`Caption`}<input className={pageInput} maxLength={300} value={item.caption} onChange={e => change(index, { caption: e.target.value })} /></label>
        <button type="button" className="desk-button" onClick={() => onChange({ ...section, payload: { ...section.payload, items: items.filter((_, n) => n !== index) } })}>{t`Remove card ${ph({ number: index + 1 })}`}</button>
      </div>)}
      <button type="button" className="desk-button justify-self-start" disabled={items.length >= 12 || !assets.length} onClick={() => onChange({ ...section, payload: { ...section.payload, items: [...items, { asset_id: assets[0].id, name: "", caption: "" }] } })}>{t`Add card design`}</button>
    </div>;
  }
  if (section.type === "timeline") {
    const entries = section.payload.entries;
    const change = (index: number, patch: Partial<typeof entries[number]>) => onChange({ ...section, payload: { ...section.payload, entries: entries.map((entry, n) => n === index ? { ...entry, ...patch } : entry) } });
    return <div className="grid gap-3">{entries.map((entry, index) => <div key={entry.id} className={row}>
      <label className={pageLabel}>{t`When ${ph({ number: index + 1 })}`}<input className={pageInput} maxLength={60} value={entry.when} onChange={e => change(index, { when: e.target.value })} /></label>
      <label className={pageLabel}>{t`Heading`}<input className={pageInput} required maxLength={120} value={entry.heading} onChange={e => change(index, { heading: e.target.value })} /></label>
      <label className={pageLabel}>{t`Details`}<textarea className={pageInput} rows={2} maxLength={600} value={entry.body} onChange={e => change(index, { body: e.target.value })} /></label>
      <button type="button" className="desk-button" onClick={() => onChange({ ...section, payload: { ...section.payload, entries: entries.filter((_, n) => n !== index) } })}>{t`Remove milestone ${ph({ number: index + 1 })}`}</button>
    </div>)}<button type="button" className="desk-button justify-self-start" disabled={entries.length >= 30} onClick={() => onChange({ ...section, payload: { ...section.payload, entries: [...entries, { id: crypto.randomUUID(), when: "", heading: "", body: "" }] } })}>{t`Add milestone`}</button></div>;
  }
  if (section.type === "image_text") {
    const p = section.payload;
    const set = (patch: Partial<typeof p>) => onChange({ ...section, payload: { ...p, ...patch } });
    return <div className="grid gap-3">
      <AssetSelect label={t`Image`} value={p.asset_id} assets={assets} allowNone onChange={id => set({ asset_id: id })} />
      <label className={pageLabel}>{t`Image position`}<select className={pageInput} value={p.image_side} onChange={e => set({ image_side: e.target.value as "left" | "right" })}><option value="left">{t`Left`}</option><option value="right">{t`Right`}</option></select></label>
      <label className={pageLabel}>{t`Text`}<textarea className={pageInput} rows={5} maxLength={3000} value={p.markdown} onChange={e => set({ markdown: e.target.value })} /></label>
    </div>;
  }
  if (section.type === "downloads") {
    const entries = section.payload.entries;
    const change = (index: number, entry: typeof entries[number]) => onChange({ ...section, payload: { ...section.payload, entries: entries.map((e, n) => n === index ? entry : e) } });
    return <div className="grid gap-3">
      <p className="text-sm text-muted">{t`Only items marked public are shown. Images come from this page's image library; use a link for PDFs and other files you host.`}</p>
      {entries.map((entry, index) => <div key={entry.id} className={row}>
        <label className={pageLabel}>{t`Download label ${ph({ number: index + 1 })}`}<input className={pageInput} required maxLength={120} value={entry.label} onChange={e => change(index, { ...entry, label: e.target.value })} /></label>
        <label className={pageLabel}>{t`Download type`}<select className={pageInput} value={entry.kind} onChange={e => change(index, e.target.value === "asset" ? { id: entry.id, label: entry.label, kind: "asset", asset_id: assets[0]?.id ?? 0, public: entry.public } : { id: entry.id, label: entry.label, kind: "link", url: "", public: entry.public })}><option value="link">{t`Link`}</option><option value="asset">{t`Image from library`}</option></select></label>
        {entry.kind === "asset" ? <AssetSelect label={t`Image`} value={entry.asset_id} assets={assets} onChange={id => change(index, { ...entry, asset_id: id ?? 0 })} />
          : <label className={pageLabel}>{t`HTTPS link`}<input className={pageInput} type="url" required pattern="https://.*" maxLength={500} value={entry.url ?? ""} onChange={e => change(index, { ...entry, url: e.target.value })} /></label>}
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={entry.public} onChange={e => change(index, { ...entry, public: e.target.checked })} />{t`Show this download publicly`}</label>
        <button type="button" className="desk-button" onClick={() => onChange({ ...section, payload: { ...section.payload, entries: entries.filter((_, n) => n !== index) } })}>{t`Remove download ${ph({ number: index + 1 })}`}</button>
      </div>)}
      <button type="button" className="desk-button justify-self-start" disabled={entries.length >= 20} onClick={() => onChange({ ...section, payload: { ...section.payload, entries: [...entries, { id: crypto.randomUUID(), label: "", kind: "link", url: "", public: false }] } })}>{t`Add download`}</button>
    </div>;
  }
  return <div className="grid gap-2">
    <label className={pageLabel}>{t`YouTube or Vimeo link`}<input className={pageInput} type="url" pattern="https://.*" maxLength={500} value={section.payload.url} onChange={e => onChange({ ...section, payload: { ...section.payload, url: e.target.value } })} /></label>
    <p className="text-sm text-muted">{t`Plays in privacy mode (YouTube no-cookie, Vimeo do-not-track). Other video sites are not accepted.`}</p>
  </div>;
}
