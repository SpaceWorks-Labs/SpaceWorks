import { QueryErrors } from "../../components/ui/QueryErrors";
import { t } from "@lingui/core/macro";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { SettingsLayout, type SettingsLayoutSection } from "../../components/layouts";
import { staffRequest } from "../../lib/api";
import { useStaffGet, type Makerspace } from "./panels/shared";
import { adminQueryState } from "./adminPresentation";
import { DeploymentModules, type ModulesResponse } from "./ModuleSettingsRows";
import { ModulesBody } from "./modules/ModulesBody";
import { buildAreas } from "./modules/moduleModel";
import { freshLimitedStaff } from "./units/limitRelease";
import { useUnitLimited } from "./units/unitLimit";
import { useModuleSwitches } from "./modules/useModuleSwitches";
import { listSpaceRoles } from "./panels/staffRoles/staffRolesApi";
import { CapabilityPurgeDrawer } from "./platformSpaceKeys/CapabilityPurgeDrawer";
import { ModulePurgeDrawer } from "./modules/ModulePurgeDrawer";

export function ModulesPanel({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const modules = useStaffGet<ModulesResponse>(["modules", makerspaceId], `/admin/makerspace/${makerspaceId}/modules`);
  const settings = useQuery({ queryKey: ["makerspace-settings", makerspaceId], queryFn: () => staffRequest<Makerspace>(`/admin/makerspaces/${makerspaceId}`) });
  const roles = useQuery({ queryKey: ["staff", "roles", makerspaceId], queryFn: () => listSpaceRoles(makerspaceId), retry: false });
  const switches = useModuleSwitches(makerspaceId);
  const unitLimited = useUnitLimited(makerspaceId);
  const [purgeSpaceId, setPurgeSpaceId] = useState<number | null>(null);
  const [modulePurgeSpaceId, setModulePurgeSpaceId] = useState<number | null>(null);
  const canPurge = Boolean(modules.data?.deployment);
  const space = settings.data;
  const groups = modules.data?.groups;
  const locks = modules.data?.feature_locks;
  const requirements = modules.data?.feature_requirements;
  const areas = useMemo(() => buildAreas(groups ?? [], settings.data?.enabled_features ?? [], locks ?? {}, requirements ?? {}),
    [groups, settings.data?.enabled_features, locks, requirements]);
  const sections: SettingsLayoutSection[] = [
    { id: "modules", rows: <ModulesBody areas={areas} roles={roles.data ?? []} switches={switches} limitedStaff={modules.data?.limited_staff} openWork={modules.data?.open_work} askLimits={() => freshLimitedStaff(client, makerspaceId)} unitLimited={unitLimited} /> },
    { id: "data-kept", title: t`When you switch something off`, rows: <div className="grid gap-2 text-sm text-muted">
      <p>{t`Switching an area off keeps its data. When you switch it back on, you may need to turn its sub-settings back on. Deleting an area's data is a separate, explicit step that only the platform administrator can take.`}</p>
      {canPurge && space ? <button type="button" className="w-fit font-semibold text-ink underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
        onClick={() => setPurgeSpaceId(makerspaceId)}>{t`Open this space's capability purge`}</button> : null}
      {canPurge && space ? <button type="button" className="desk-button w-fit"
        onClick={() => setModulePurgeSpaceId(makerspaceId)}>{t`Open this space's module purge`}</button> : null}
    </div> },
    ...(modules.data?.deployment ? [{ id: "deployment", title: t`Deployment`, rows: <DeploymentModules deployment={modules.data.deployment} /> }] : []),
  ];
  return <><QueryErrors queries={[settings, roles]} /><SettingsLayout header={{ title: t`Areas & add-ons`, subtitle: t`Turn whole areas (Inventory, Machines, Events, Bookings, Shop) and add-ons (SMS, chat apps, analytics) on or off for this space, with the features inside each. Group them by area or by the role that uses them.` }}
    state={adminQueryState(modules, "modules")} isEmpty={!groups || groups.length === 0}
    empty={{ message: t`Nothing to switch on yet. Ask whoever runs your server to check its configuration.` }}
    sections={sections} />
    {purgeSpaceId === makerspaceId && canPurge && space ? <CapabilityPurgeDrawer card={{ id: makerspaceId, name: space.name }} onClose={() => setPurgeSpaceId(null)} /> : null}
    {modulePurgeSpaceId === makerspaceId && canPurge && space ? <ModulePurgeDrawer spaceId={makerspaceId} name={space.name}
      labels={Object.fromEntries(areas.flatMap(area => area.cards.map(card => [card.key, card.label])))} onClose={() => setModulePurgeSpaceId(null)} /> : null}
  </>;
}
