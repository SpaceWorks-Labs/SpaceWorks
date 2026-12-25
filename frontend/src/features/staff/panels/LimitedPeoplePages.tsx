import { t } from "@lingui/core/macro";
import { lazy } from "react";

import { ListLayout } from "../../../components/layouts";
import { featureEnabled } from "../../../lib/features";
import { useOpsTabs } from "../opsPresentation";
import { MembersUnitsTab } from "../units/MembersUnitsTab";
import { useUnitLimited } from "../units/unitLimit";
import type { Makerspace } from "./shared";

// This module is part of the console's first download (the tab router renders it on every tab), so the two
// card pages, which carry the card designer, load only when one of them is opened.
const ProgrammesTab = lazy(() => import("../../organizations/idProgrammes/ProgrammesTab").then((m) => ({ default: m.ProgrammesTab })));
const DesignTab = lazy(() => import("./memberCards/DesignTab").then((m) => ({ default: m.DesignTab })));

// UI-FIX-ROLES M2. A custom role may hold only a unit, ID-programme or card-design-approval action. These
// pages reuse the sections that already exist (Members › Units, Cards › ID programmes, Cards › Card design),
// without the sibling sections whose endpoints need `manage_members` or the member-card actions.

/** Routes the Cards and Members tabs to their limited page when the actor lacks the full panel's action (M2). */
export function LimitedPeopleTab({ activeTab, makerspace, actions, isSuperadmin, allowedTabs }: {
  activeTab: string; makerspace: Makerspace; actions: readonly string[]; isSuperadmin: boolean; allowedTabs: readonly string[];
}) {
  const has = (action: string) => isSuperadmin || actions.includes(action);
  const features = makerspace.enabled_features ?? [];
  if (activeTab === "members" && !has("manage_members") && allowedTabs.includes("members")) {
    return <UnitsOnlyMembersPage key={makerspace.id} makerspaceId={makerspace.id} enabledFeatures={features} canManageUnits={has("manage_member_units")} />;
  }
  const fullCards = has("manage_members") || has("manage_member_cards") || has("scan_member_cards");
  if (activeTab === "cards" && !fullCards && allowedTabs.includes("cards")) {
    return <CardProgrammesPage key={makerspace.id} makerspaceId={makerspace.id} enabledFeatures={features}
      canViewProgrammes={has("view_id_programmes") || has("manage_id_programmes")} canApproveDesigns={has("approve_card_designs")} />;
  }
  return null;
}

/** The Members tab for a role holding a unit action but not `manage_members`: the unit tree alone. */
export function UnitsOnlyMembersPage({ makerspaceId, canManageUnits, enabledFeatures }: {
  makerspaceId: number; canManageUnits: boolean; enabledFeatures: string[];
}) {
  return <ListLayout header={{ title: t`Member units`, subtitle: t`The unit tree your role covers.` }} state={{ status: "ready" }}
    isEmpty={false} empty={{ message: "" }}
    body={{ kind: "rows", rows: <MembersUnitsTab makerspaceId={makerspaceId} canManageUnits={canManageUnits}
      importOn={featureEnabled(enabledFeatures, "membership.import")} /> }} />;
}

/** The Cards tab for a role holding only ID-programme or card-design-approval actions. */
export function CardProgrammesPage({ makerspaceId, enabledFeatures, canViewProgrammes, canApproveDesigns }: {
  makerspaceId: number; enabledFeatures: string[]; canViewProgrammes: boolean; canApproveDesigns: boolean;
}) {
  const unitLimited = useUnitLimited(makerspaceId);
  const programmesOn = canViewProgrammes && !unitLimited && featureEnabled(enabledFeatures, "membership.id_programmes");
  const choices = [
    ...(programmesOn ? [{ key: "programmes", label: t`ID programmes` }] : []),
    ...(canApproveDesigns ? [{ key: "design", label: t`Card design` }] : []),
  ];
  const tabs = useOpsTabs("cardsTab", choices, choices[0]?.key ?? "programmes");
  return <div onClickCapture={tabs.onClickCapture}>
    <ListLayout width={tabs.active === "design" ? "wide" : "default"} header={{ title: t`Member cards` }}
      tabs={choices.length > 1 ? tabs.tabs : undefined} activeTab={tabs.active} state={{ status: "ready" }}
      isEmpty={choices.length === 0} empty={{ message: canViewProgrammes && unitLimited ? t`ID programmes cover the whole space, and your role is limited to one unit.`
        : t`No card pages are switched on for your role in this space.` }}
      body={{ kind: "rows", rows: tabs.active === "design" && canApproveDesigns
        ? <DesignTab makerspaceId={makerspaceId} numberingOn={featureEnabled(enabledFeatures, "membership.card_numbering")} />
        : programmesOn ? <ProgrammesTab makerspaceId={makerspaceId}
          sheetImport={featureEnabled(enabledFeatures, "membership.id_programmes_import_sheets")} /> : null }} />
  </div>;
}
