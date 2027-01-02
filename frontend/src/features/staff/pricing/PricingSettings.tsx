import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { Tabs } from "../../../components/ui";
import { capabilityOn } from "../../../lib/features";
import { DiscountsPanel } from "./DiscountsPanel";
import { PricingCurrency } from "./PricingCurrency";
import { PricingDomainCard } from "./PricingDomainCard";
import { installedDomains, pricingApi, pricingKeys, type PricingDomain } from "./pricingApi";
import { staffChargesOn } from "../useStaffChargesOn";
import { UnitLimitNote, useUnitLimited } from "../units/unitLimit";

type Space = { id: number; enabled_modules?: string[]; enabled_features?: string[] };

/**
 * Settings > Pricing: the currency, one rate card per installed area, then member discounts.
 * Only the Space Manager (or the superadmin) opens Settings, so the page edits by default;
 * `canManageMakerspace={false}` is the delegated view (currency and discounts read-only,
 * each rate card still follows the server's per-card `editable`).
 */
export function PricingSettings({ makerspace, canManageMakerspace: managesSpace = true }: { makerspace: Space; canManageMakerspace?: boolean }) {
  const unitLimited = useUnitLimited(makerspace.id, capabilityOn(makerspace, "charges.pricing"));
  const canManageMakerspace = managesSpace && !unitLimited;
  const modules = makerspace.enabled_modules ?? [];
  const domains = installedDomains(modules);
  const [active, setActive] = useState<string>(domains[0]?.domain ?? "loans");
  const discountsOn = capabilityOn(makerspace, "charges.discounts");
  // The discount editor shows amounts in the space's currency (the same cached query the currency control reads).
  const currency = useQuery({ queryKey: pricingKeys.currency(makerspace.id), queryFn: () => pricingApi.currency(makerspace.id),
    retry: false, enabled: discountsOn });
  // Without finance access the currency endpoint 404s; the lending rate card (always installed) carries it too.
  const loansCard = useQuery({ queryKey: pricingKeys.card(makerspace.id, "loans"), queryFn: () => pricingApi.card(makerspace.id, "loans"),
    enabled: discountsOn && Boolean(currency.error) });
  const code = currency.data?.default_currency ?? loansCard.data?.currency ?? "";
  if (!capabilityOn(makerspace, "charges.pricing")) return null;
  return <div className="grid min-w-0 gap-6 py-5">
    {unitLimited ? <UnitLimitNote /> : null}
    <PricingCurrency makerspaceId={makerspace.id} canEdit={canManageMakerspace} />
    <Tabs label={t`Pricing areas`} tabs={domains.map(entry => ({ key: entry.domain, label: entry.label }))} activeKey={active}
      onChange={setActive}>
      {/* #184: a domain whose charges are off is free, so its rate card gives way to one line (the switches stay in feature settings). */}
      {staffChargesOn(makerspace, active as PricingDomain) ? <PricingDomainCard key={active} makerspaceId={makerspace.id} domain={active} />
        : <p className="text-sm text-muted">{t`${ph({ domainLabel: domains.find(entry => entry.domain === active)?.label ?? t`This area` })}: charges are off in this space, so it is free.`}</p>}
    </Tabs>
    {discountsOn ? <DiscountsPanel makerspaceId={makerspace.id}
      currency={code} domains={[...domains.map(entry => entry.domain), ...(modules.includes("shop") ? ["shop" as PricingDomain] : [])]}
      membershipOn={modules.includes("membership")} canEdit={canManageMakerspace} /> : null}
  </div>;
}
