import { t } from "@lingui/core/macro";
import type { SettingsLayoutSection } from "../../../components/layouts";
import { EligibilitySettings } from "./EligibilitySettings";

/** Settings > Who can use (decision 977): Space Manager only; the server refuses everyone else with 403. */
export function eligibilitySettingsSections(space: { id: number }, canManageMakerspace: boolean): SettingsLayoutSection[] {
  if (!canManageMakerspace) return [];
  return [{ id: "eligibility", title: t`Who can use`,
    description: t`Set who may book, register, borrow, buy and visit, for each part of your space.`,
    rows: <EligibilitySettings key={`eligibility-${space.id}`} makerspaceId={space.id} /> }];
}
