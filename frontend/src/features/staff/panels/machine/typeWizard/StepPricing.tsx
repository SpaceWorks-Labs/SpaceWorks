import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { RouteLink } from "../../../../../components/ui/RouteLink";
import { LoadedForm } from "../../../LoadedForm";
import { getMachineTypePricing, machineKeys, setMachineTypePricing } from "../../../machinesApi";
import { usePriceDropCheck } from "../../../priceDrop/usePriceDropCheck";
import { WholeSpaceFieldset } from "../../../units/unitLimit";
import { useStaffChargesOn } from "../../../useStaffChargesOn";
import { useReportUnsaved } from "./unsavedStep";
import type { StepProps } from "./wizardTypes";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

const CHARGE_BY = (): Record<string, string> => ({ time: t`by machine time`, material: t`by material used`, job: t`per job`, none: t`not charged` });

type Pricing = Awaited<ReturnType<typeof getMachineTypePricing>>;
type Draft = { rate?: string; flat?: string; enabled?: boolean };

function PricingForm({ ctx, pricing }: StepProps & { pricing: Pricing }) {
  const type = ctx.machineType!;
  const client = useQueryClient();
  const row = pricing.results.find(item => item.machine_type_id === type.id);
  const [draft, setDraft] = useState<Draft>({});
  const body = () => ({ rate_per_unit: draft.rate ?? row?.rate_per_unit ?? "0.00", flat_fee: draft.flat ?? row?.flat_fee ?? "0.00", payment_enabled: draft.enabled ?? row?.payment_enabled ?? false });
  const save = useMutation({ mutationFn: (_sent: Draft) => setMachineTypePricing(ctx.makerspaceId, type.id, body()), onSuccess: async (result, sent) => {
    // The answer goes into the cache: a slow or failed reload must not bring the old price back (screens-02b-r2 F2).
    const key = machineKeys.pricing(ctx.makerspaceId);
    await client.cancelQueries({ queryKey: key });
    client.setQueryData<Pricing>(key, now => now && { ...now, results: [...now.results.filter(item => item.machine_type_id !== type.id), result] });
    void client.invalidateQueries({ queryKey: key });
    setDraft(current => current === sent ? {} : current);
  } });
  const drop = usePriceDropCheck(ctx.makerspaceId);
  const submit = async () => { if (await drop.check(`/admin/makerspace/${ctx.makerspaceId}/machine-type-pricing/${type.id}`, "PUT", body())) save.mutate(draft); };
  const edit = (patch: Draft) => { save.reset(); setDraft({ ...draft, ...patch }); };
  useReportUnsaved(Object.keys(draft).length > 0);
  const currency = pricing.currency ?? "";
  return <>
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <label className="grid gap-1 text-sm">{t`Rate per unit (${currency})`}<input className="desk-input tabular-nums" type="number" min="0" step="any" value={draft.rate ?? row?.rate_per_unit ?? "0.00"} onChange={event => edit({ rate: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Flat fee (${currency})`}<input className="desk-input tabular-nums" type="number" min="0" step="any" value={draft.flat ?? row?.flat_fee ?? "0.00"} onChange={event => edit({ flat: event.target.value })} /></label>
      <label className="flex min-h-11 items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={draft.enabled ?? row?.payment_enabled ?? false} onChange={event => edit({ enabled: event.target.checked })} />{t`Enable payment`}</label>
      <div><button type="submit" className="desk-button-primary min-h-11" disabled={save.isPending || drop.checking}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save pricing`}</button></div>
    </form>
    {save.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Pricing saved.`}</LiveStatus> : null}
    {save.error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
    {drop.dialog}
  </>;
}

/** Step 5: the type's rate card, through the existing machine-type-pricing endpoint. Member and non-member prices are automatic discounts. */
export function StepPricing({ ctx }: StepProps) {
  const chargesOn = useStaffChargesOn("machines", ctx.makerspaceId);
  const pricing = useQuery({ queryKey: machineKeys.pricing(ctx.makerspaceId), queryFn: () => getMachineTypePricing(ctx.makerspaceId), enabled: chargesOn });
  const hint = ctx.spec ? CHARGE_BY()[ctx.spec.pricing.charge_by] : undefined;
  if (!chargesOn) return <p className="text-sm text-muted">{t`Machine charges are off in this space, so machine use is free. Turn charges on in settings to price this type.`}</p>;
  return <div className="grid gap-3">
    {hint ? <p className="text-sm text-muted">{t`The template suggests charging ${hint}.`}</p> : null}
    <p className="text-sm text-muted">{t`Member and non-member prices are set with automatic discounts, not separate rate cards.`} <RouteLink className="underline" href={ctx.hrefFor("settings")}>{t`Open pricing settings`}</RouteLink></p>
    <LoadedForm query={pricing} label={t`Loading pricing…`}>{saved => <WholeSpaceFieldset makerspaceId={ctx.makerspaceId}><PricingForm ctx={ctx} pricing={saved} /></WholeSpaceFieldset>}</LoadedForm>
  </div>;
}
