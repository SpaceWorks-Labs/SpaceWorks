// The brand kit (decision 344(b)): the space's own colours (from its theme, via GET .../brand-kit) first, then the
// SpaceWorks palette, offered as one-click swatches under every colour field of the studio. The server normalises
// the space colours to #RRGGBB and the swatch is applied through the same validated path as a typed colour.
import { useQuery } from "@tanstack/react-query";
import { ph, t } from "@lingui/core/macro";
import { createContext, useContext, type ReactNode } from "react";

import { staffRequest } from "../../lib/api";
import { brandKitKey, type SpaceBrandKit } from "./brandApi";
import type { BrandKit } from "./brandKitTypes";
import { HEX } from "./documentColours";
import { brandSwatches } from "./quickEdits";
import { rgbCss } from "./studioMath";

export type { BrandKit };
export type Swatch = { label: string; hex: string };

const BrandContext = createContext<Swatch[] | null>(null);

/** A card design reads its kit through the design route; a certificate (id 0) reads the space's own kit route. */
export function useBrandKit(designId: number, enabled = true, makerspaceId?: number) {
  const space = designId <= 0 && makerspaceId ? makerspaceId : undefined;
  return useQuery({ queryKey: brandKitKey(designId, space), enabled: enabled && (designId > 0 || space !== undefined), staleTime: 5 * 60_000,
    queryFn: () => staffRequest<SpaceBrandKit>(space !== undefined ? `/admin/makerspaces/${space}/card-brand-kit` : `/admin/card-designs/${designId}/brand-kit`) });
}

/** Space colours, saved colours and logo colours first, then the product palette, without duplicates; anything not #RRGGBB is dropped. */
export function kitSwatches(kit: BrandKit | undefined): Swatch[] {
  const seen = new Set<string>();
  const saved = (kit?.saved_colours ?? []).map((hex) => ({ label: t`Saved colour`, hex }));
  const logo = (kit?.logo_colours ?? []).map((colour) => ({ label: t`From the logo`, hex: colour.hex }));
  return [...(kit?.colours ?? []), ...saved, ...logo, ...brandSwatches()].filter((swatch) => {
    const hex = swatch.hex.toUpperCase();
    if (!HEX.test(hex) || seen.has(hex)) return false;
    seen.add(hex);
    return true;
  }).map((swatch) => ({ label: swatch.label, hex: swatch.hex.toUpperCase() }));
}

export function BrandKitProvider({ designId, makerspaceId, children }: { designId: number; makerspaceId?: number; children: ReactNode }) {
  const kit = useBrandKit(designId, true, makerspaceId);
  return <BrandContext.Provider value={kitSwatches(kit.data)}>{children}</BrandContext.Provider>;
}

/** The swatch row a colour field shows when a brand kit is in scope (nothing outside the studio). */
export function BrandSwatchRow({ label, value, onPick, disabled }: {
  label: string; value: string | null | undefined; onPick: (hex: string) => void; disabled?: boolean;
}) {
  const swatches = useContext(BrandContext);
  if (!swatches?.length) return null;
  return <div role="group" aria-label={t`${label}: brand colours`} className="flex flex-wrap gap-1">
    {swatches.map((swatch) => <button key={swatch.hex} type="button" disabled={disabled} title={t`${ph({ swatchLabel: swatch.label })} (${ph({ hex: swatch.hex })})`}
      aria-label={t`${ph({ swatchLabel: swatch.label })} (${ph({ hex: swatch.hex })})`} aria-pressed={value?.toUpperCase() === swatch.hex}
      onClick={() => onPick(swatch.hex)}
      className={`h-7 w-7 rounded-control border focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus disabled:opacity-40 ${value?.toUpperCase() === swatch.hex ? "border-ink ring-2 ring-accent-ink" : "border-line"}`}
      style={{ background: rgbCss(swatch.hex) }} />)}
  </div>;
}
