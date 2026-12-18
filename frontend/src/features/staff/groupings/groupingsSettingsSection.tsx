import { t } from "@lingui/core/macro";
import type { SettingsLayoutSection } from "../../../components/layouts";
import { GroupingsSwitches } from "./GroupingsSwitches";

type Space = { id: number; enabled_modules?: string[]; enabled_features?: string[] };

/**
 * Settings > People > Member groupings (decision 960): the two switches. The dimensions, values and smart groups
 * are edited under Members > Groups once the switch is on. Present for the Space Manager whenever membership is installed.
 */
export function groupingsSettingsSections(space: Space, canManageMakerspace: boolean): SettingsLayoutSection[] {
  if (!canManageMakerspace || !(space.enabled_modules ?? []).includes("membership")) return [];
  return [{ id: "groupings", title: t`Member groupings`,
    description: t`Slice members by region, skill level or anything you define, and limit staff to some of them.`,
    rows: <GroupingsSwitches key={`grouping-switches-${space.id}`} space={space} /> }];
}
