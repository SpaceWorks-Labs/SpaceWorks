// Inspector "Mirror" section for the layers whose own inspector has no mirror switch (shapes, bands, logos): the same
// flip_x / flip_y keys the toolbar's Mirror buttons set. Images, photos and icons already have their own Mirror toggle.
import { t } from "@lingui/core/macro";

import { Toggle } from "./inspectorFields";
import type { InspectorSectionProps } from "./studioRegistry/types";

export const MIRROR_KINDS = new Set(["shape", "band", "logo"]);

export function MirrorSection({ layer, disabled, onChange }: InspectorSectionProps) {
  return <div className="grid gap-1">
    <Toggle label={t`Mirror left to right`} checked={Boolean(layer.flip_x)} disabled={disabled} onChange={(flip_x) => onChange({ flip_x })} />
    <Toggle label={t`Mirror top to bottom`} checked={Boolean(layer.flip_y)} disabled={disabled} onChange={(flip_y) => onChange({ flip_y })} />
  </div>;
}
