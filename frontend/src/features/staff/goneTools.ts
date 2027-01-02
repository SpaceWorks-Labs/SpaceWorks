import { plural, t } from "@lingui/core/macro";
import type { HardwareRequest } from "./panels/Queues";
import type { ReturnRequestValues } from "./panels/QueuesModalTypes";

type Item = HardwareRequest["items"][number];

/** A reload (decision 2434) can take tracked tools off a line while a form still holds an answer for them. */
export const isStillOut = (item: Item, assetId: number) => (item.issued_assets ?? []).some((asset) => asset.asset_id === assetId);

/** The answers without those tools, each line's counts following what is left. */
export function withoutGoneTools(row: HardwareRequest, resolutions: ReturnRequestValues["resolutions"]) {
  return resolutions.map((value) => {
    const item = row.items.find((entry) => entry.id === value.item_id);
    if (!item || !value.assets) return value;
    const assets = value.assets.filter((asset) => isStillOut(item, asset.asset_id));
    if (assets.length === value.assets.length) return value;
    const count = (outcome: string) => assets.filter((asset) => asset.outcome === outcome).length;
    return { ...value, assets, returned: count("returned"), damaged: count("damaged"), missing: count("missing") };
  });
}

export const goneToolsNotice = (gone: number) => gone === 0 ? "" : t({
  id: "offline423.tools_gone",
  message: plural(gone, {
    one: "# tool is no longer out, so it was taken off this form.",
    other: "# tools are no longer out, so they were taken off this form.",
  }),
});
