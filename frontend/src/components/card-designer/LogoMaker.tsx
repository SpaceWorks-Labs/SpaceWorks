// The simple logo maker (CARD-STUDIO-CANVA B4): initials on a shape, with an optional icon, drawn live and saved as the
// space logo through the existing logo route. No artwork leaves the browser until "Save as the space logo".
import { formatNumber } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import { useSaveLogo, type SpaceBrandKit } from "./brandApi";
import { iconPaths } from "./IconLayerView";
import { IconPicker } from "./IconPicker";
import { ColourInput, SelectInput } from "./inspectorFields";
import { initialsOf, layout, LOGO_SHAPES, MAX_INITIALS, pairRatio, renderLogoPng, shapePath, fontFace, logoWeight, type LogoShape, type LogoSpec } from "./logoCanvas";
import { StudioFontPicker } from "./StudioFontPicker";
import { MINIMUM_RATIO } from "./contrast";
import { LiveStatus } from "../ui/LiveStatus";

const SHAPE_LABELS = (): Record<LogoShape, string> => ({ circle: t`Circle`, rounded: t`Rounded square`, hexagon: t`Hexagon`, star: t`Star` });
const PREVIEW = 160;

export function LogoPreview({ spec, label }: { spec: LogoSpec; label: string }) {
  const place = layout(spec);
  return <svg role="img" aria-label={label} viewBox={`0 0 ${PREVIEW} ${PREVIEW}`} className="h-40 w-40 rounded-control border border-line bg-surface">
    <path d={shapePath(spec.shape, PREVIEW)} fill={spec.background} />
    {place.icon && spec.icon ? <g transform={`translate(${place.icon.x * PREVIEW} ${place.icon.y * PREVIEW}) scale(${(place.icon.size * PREVIEW) / 24})`}>
      {iconPaths(spec.icon).map((d, index) => <path key={index} d={d} fill={spec.foreground} fillRule="evenodd" />)}
    </g> : null}
    <text x={PREVIEW / 2} y={place.text.y * PREVIEW} textAnchor="middle" dominantBaseline="central" fill={spec.foreground}
      fontSize={place.text.size * PREVIEW} fontFamily={`"${fontFace(spec.font)}", sans-serif`} fontWeight={logoWeight(spec.font)}>{spec.initials}</text>
  </svg>;
}

export function LogoMaker({ designId, kit, disabled, onSaved }: { designId: number; kit: SpaceBrandKit; disabled?: boolean; onSaved?: () => void }) {
  const [spec, setSpec] = useState<LogoSpec>({ initials: initialsOf(kit.makerspace_name ?? ""), shape: "circle",
    background: kit.logo_colours?.[0]?.hex ?? kit.colours[0]?.hex ?? "#006E63", foreground: "#FFFFFF", font: "Outfit" });
  const save = useSaveLogo(designId, kit.makerspace_id);
  const saving = useRef(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const ratio = pairRatio(spec.foreground, spec.background);
  const letters = spec.initials || t`no letters`;
  const shapeName = SHAPE_LABELS()[spec.shape];
  const patch = (change: Partial<LogoSpec>) => { setSpec({ ...spec, ...change }); save.reset(); setFailure(null); };
  async function saveLogo() {
    if (disabled || saving.current) return;
    saving.current = true;
    setBusy(true);
    setFailure(null);
    try {
      const blob = await renderLogoPng(spec);
      await save.mutateAsync(blob);
      onSaved?.();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : t`The logo could not be saved.`);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }
  return <fieldset className="grid min-w-0 gap-3" disabled={disabled || busy}>
    <LogoPreview spec={spec} label={t`Logo preview: ${letters} on a ${shapeName}`} />
    <label className="grid gap-1 text-xs font-semibold text-muted">
      <span>{t`Letters (1 to ${MAX_INITIALS})`}</span>
      <input className="desk-input min-h-11 uppercase" value={spec.initials} maxLength={MAX_INITIALS} disabled={disabled}
        onChange={(event) => patch({ initials: Array.from(event.target.value.toUpperCase()).slice(0, MAX_INITIALS).join("") })} />
    </label>
    <SelectInput label={t`Shape`} value={spec.shape} disabled={disabled} onChange={(shape) => patch({ shape })}
      options={LOGO_SHAPES.map((value) => ({ value, label: SHAPE_LABELS()[value] }))} />
    <ColourInput label={t`Shape colour`} value={spec.background} disabled={disabled} onChange={(value) => value && patch({ background: value })} />
    <ColourInput label={t`Letter colour`} value={spec.foreground} disabled={disabled} onChange={(value) => value && patch({ foreground: value })} />
    <p role="status" className={`text-xs ${ratio >= MINIMUM_RATIO ? "text-success-ink" : "text-warn-ink"}`}>
      {ratio >= MINIMUM_RATIO ? t`Readable: contrast ${ph({ ratio: formatNumber(ratio, { maximumFractionDigits: 1, minimumFractionDigits: 1 }) })}:1 (AA).` : t`Hard to read: contrast ${ph({ ratio: formatNumber(ratio, { maximumFractionDigits: 1, minimumFractionDigits: 1 }) })}:1; aim for ${MINIMUM_RATIO}:1 or more.`}</p>
    <StudioFontPicker family={spec.font} weight={logoWeight(spec.font)} disabled={disabled} onChange={(font) => patch({ font })} />
    <IconPicker label={t`Icon (optional)`} value={spec.icon ?? ""} disabled={disabled} onPick={(icon) => patch({ icon })} />
    {spec.icon ? <button type="button" className="desk-button-ghost min-h-11" disabled={disabled} onClick={() => patch({ icon: undefined })}>{t`Remove the icon`}</button> : null}
    <button type="button" className="desk-button-primary min-h-11" disabled={disabled || busy || !spec.initials} onClick={() => void saveLogo()}>
      {busy ? t`Saving…` : t`Save as the space logo`}</button>
    {failure ? <p role="alert" className="text-xs text-danger">{failure}</p> : null}
    {save.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Saved. Every logo layer set to "The space's logo" now shows it.`}</LiveStatus> : null}
  </fieldset>;
}
