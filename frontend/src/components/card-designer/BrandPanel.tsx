// The Brand rail panel (CARD-STUDIO-CANVA B1-B5): the space logo (upload with crop, or make one), colours drawn from it with AA
// hints, saved colours, heading and body fonts, and "Apply brand to both sides". Saves carry `expected_revision`, so two
// people editing the kit cannot silently overwrite each other (a 409 says so and the kit reloads).
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";

import { BoxSpinner } from "../BoxSpinner";
import { ErrorBlock } from "../ui/ErrorBlock";
import { ErrorText } from "../ui/ErrorText";
import { applyBrandFonts } from "./applyBrand";
import { useSaveBrandKit, type BrandKitChange } from "./brandApi";
import { BrandFonts, LogoColours, SavedColours } from "./BrandKitSections";
import { useBrandKit } from "./brandKit";
import { LogoMaker } from "./LogoMaker";
import { LogoUpload } from "./LogoUpload";
import type { PanelProps } from "./studioRegistry/types";

const Heading = ({ children }: { children: string }) => <h3 className="text-xs font-bold uppercase tracking-wide text-muted">{children}</h3>;

export function BrandPanel({ design, document, update, readOnly }: PanelProps) {
  const query = useBrandKit(design.id, true, design.makerspace_id);
  const kit = query.data;
  const save = useSaveBrandKit(design.id, kit);
  const [making, setMaking] = useState(false);
  const [applied, setApplied] = useState<string | null>(null);
  if (query.isLoading) return <BoxSpinner size={24} mono />;
  if (query.isError) return <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />;
  if (!kit) return <ErrorText message={t`The brand kit couldn't be loaded.`} />;
  const disabled = readOnly || save.isPending;
  const onSave = (change: BrandKitChange) => { setApplied(null); save.mutate(change); };
  function applyBrand() {
    const result = applyBrandFonts(document, { heading: kit?.heading_font, body: kit?.body_font });
    if (result.changed) update(() => result.document);
    setApplied(result.changed ? plural(ph({ changed: result.changed }), {
      one: "Brand fonts applied to # text layer on the front and back.",
      other: "Brand fonts applied to # text layers on the front and back.",
    }) : t`Nothing to change: the text already uses the brand fonts.`);
  }
  return <div className="grid gap-4">
    <section className="grid gap-2" aria-label={t`Logo`}>
      <Heading>{t`Logo`}</Heading>
      {kit.logo_url ? <img src={kit.logo_url} alt={t`The current space logo`} className="h-20 w-20 rounded-control border border-line bg-surface object-contain" />
        : <p className="text-sm text-muted">{t`No logo yet.`}</p>}
      <LogoUpload designId={design.id} makerspaceId={kit.makerspace_id} disabled={readOnly} />
      <button type="button" className="desk-button min-h-11" aria-expanded={making} onClick={() => setMaking(!making)}>{making ? t`Close the logo maker` : t`Make a logo`}</button>
      {making ? <LogoMaker designId={design.id} kit={kit} disabled={readOnly} onSaved={() => setMaking(false)} /> : null}
    </section>
    <section className="grid gap-2" aria-label={t`Colours from the logo`}>
      <Heading>{t`Colours from the logo`}</Heading>
      <LogoColours kit={kit} disabled={disabled} onSave={onSave} />
    </section>
    <section className="grid gap-2" aria-label={t`Saved colours`}>
      <Heading>{t`Saved colours`}</Heading>
      <SavedColours kit={kit} disabled={disabled} onSave={onSave} />
    </section>
    <section className="grid gap-2" aria-label={t`Brand fonts`}>
      <Heading>{t`Brand fonts`}</Heading>
      <BrandFonts kit={kit} disabled={disabled} onSave={onSave} />
      <button type="button" className="desk-button-primary min-h-11" disabled={readOnly || (!kit.heading_font && !kit.body_font)} onClick={applyBrand}>
        {t`Apply brand to both sides`}</button>
      <p className="text-xs text-muted">{t`Larger text gets the heading font, the rest gets the body font, on the front and the back. One undo step.`}</p>
      <p role="status" className="text-sm text-muted empty:sr-only">{applied}</p>
    </section>
    {save.isError ? <ErrorText message={save.error instanceof Error ? save.error.message : t`The brand kit could not be saved.`} /> : null}
  </div>;
}
