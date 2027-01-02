import { ph, t } from "@lingui/core/macro";
import { capabilityOn, featureEnabled } from "../../lib/features";
import type { SettingsSpace } from "./settingsCatalogAccess";

// Decision 248 (C1b): the area reports and exports added this release, findable from the command palette.
// Mirrors the actions and sources in operations/report_definitions_completeness.py.
// The inventory sources also require the loans master switch in operations/report_sources.py.
const REPORTS = (): { key: string; label: string; actions: string[]; modules?: string[]; feature?: string }[] => [
  { key: "inventory-valuation", label: t`Inventory valuation`, actions: ["edit_inventory"], modules: ["public_inventory"], feature: "loans.enabled" },
  { key: "inventory-utilisation-by-category", label: t`Inventory use by category`, actions: ["view_inventory"], modules: ["public_inventory"], feature: "loans.enabled" },
  { key: "overdue-by-borrower", label: t`Overdue items by borrower`, actions: ["view_inventory"], modules: ["request_workflow"], feature: "loans.enabled" },
  { key: "incidents-register", label: t`Incidents register`, actions: ["manage_makerspace", "manage_machines", "edit_inventory",
    "manage_events", "manage_bookings", "work_repairs", "run_maintenance"], feature: "safety.incidents" },
  { key: "machine-jobs", label: t`Machine jobs register`, actions: ["manage_machines"], modules: ["machines", "machine_service"] },
  // Decision 329: `certification-holders` is retired history (listed only where records exist), not promoted here.
  { key: "roster-export", label: t`Member roster`, actions: ["manage_members"], modules: ["membership"] },
  { key: "guest-passes-export", label: t`Guest passes`, actions: ["manage_members"], modules: ["membership"], feature: "membership.guest_passes" },
  { key: "volunteer-hours-export", label: t`Volunteer hours`, actions: ["manage_members"], modules: ["membership"], feature: "membership.volunteer_credit" },
  { key: "minors-consent-export", label: t`Minors and guardian consent`, actions: ["manage_members"], modules: ["membership"], feature: "membership.minors" },
  { key: "staff-roster-export", label: t`Staff roster`, actions: ["manage_makerspace"] },
];

export function reportCommands(actions: readonly string[], allowedTabs: readonly string[], isSuperadmin: boolean, space?: SettingsSpace) {
  const modules = space?.enabled_modules;
  if (!allowedTabs.includes("reports") || (modules && !modules.includes("reports"))) return [];
  return REPORTS().filter(report => {
    if (modules && report.modules?.some(module => !modules.includes(module))) return false;
    if (space?.enabled_features && report.feature) {
      const enabled = modules ? capabilityOn(space, report.feature) : featureEnabled(space.enabled_features, report.feature);
      if (!enabled) return false;
    }
    return isSuperadmin || report.actions.some(action => actions.includes(action));
  })
    .map(report => ({ key: `report-${report.key}`, label: t`Report: ${ph({ reportLabel: report.label })}`, tab: "reports", query: { report: report.key } }));
}
