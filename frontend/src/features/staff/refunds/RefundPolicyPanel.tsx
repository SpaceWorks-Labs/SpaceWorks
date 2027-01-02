import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Callout } from "../../../components/ui";
import { RefundPolicyCard } from "./RefundPolicyCard";
import { RefundMembershipPolicies } from "./RefundMembershipPolicies";
import {
  listRefundPolicies, refundPolicyKey, removeRefundPolicy, saveRefundPolicy, type PolicyBody, type RefundPolicy,
} from "./refundsApi";
import { UnitLimitNote, useUnitLimited } from "../units/unitLimit";
import { LogoLoader } from "../../../components/LogoLoader";

const AREA_TITLES: Record<RefundPolicy["area"], string> = { events: t`Events`, bookings: t`Bookings`, membership: t`Memberships` };

/** Read-only for anyone without manage_makerspace; the API enforces it either way. */
export function RefundPolicyPanel({ makerspaceId, canEdit: managesSpace }: { makerspaceId: number; canEdit: boolean }) {
  const unitLimited = useUnitLimited(makerspaceId);
  const canEdit = managesSpace && !unitLimited;
  const policies = useQuery({ queryKey: refundPolicyKey(makerspaceId), queryFn: () => listRefundPolicies(makerspaceId) });
  if (policies.isLoading) return <LogoLoader label={t`Loading refund policy…`} size={48} className="min-h-16 py-3" />;
  if (policies.error || !policies.data) return <Callout size="inline" tone="danger" lead={t`Couldn't load the refund policy.`}
    body={t`Try again in a moment.`} />;
  const defaults = policies.data.filter((row) => row.plan === null);
  const timed = defaults.filter((row) => row.area !== "membership");
  const membership = defaults.find((row) => row.area === "membership");
  return <div className="grid gap-4">
    {managesSpace && unitLimited ? <UnitLimitNote /> : null}
    {timed.map((policy) => <AreaCard key={policy.area} makerspaceId={makerspaceId} policy={policy} canEdit={canEdit} />)}
    {membership ? <RefundMembershipPolicies makerspaceId={makerspaceId} canEdit={canEdit}
      defaultCard={<AreaCard makerspaceId={makerspaceId} policy={membership} canEdit={canEdit} title={t`All plans`} />}
      planRules={policies.data.filter((row) => row.plan !== null)} /> : null}
  </div>;
}

function AreaCard({ makerspaceId, policy, canEdit, title }: {
  makerspaceId: number; policy: RefundPolicy; canEdit: boolean; title?: string;
}) {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: refundPolicyKey(makerspaceId) });
  const save = useMutation({ mutationFn: (body: PolicyBody) => saveRefundPolicy(makerspaceId, policy.area, body) });
  const remove = useMutation({ mutationFn: () => removeRefundPolicy(makerspaceId, policy.area), onSuccess: refresh });
  return <RefundPolicyCard title={title ?? AREA_TITLES[policy.area]} policy={policy} canEdit={canEdit}
    saving={save.isPending} removing={remove.isPending} saveError={save.error ?? remove.error}
    onSave={(body, done) => save.mutate(body, { onSuccess: () => { done(); void refresh(); } })}
    onStart={() => { save.reset(); remove.reset(); }} onRemove={() => remove.mutate()} />;
}
