import { t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsRow } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Field } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { groupedChanges } from "../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../lib/useServerDraft";

type Billing = { number_prefix: string; bill_prefix: string; payment_instructions: string; legal_name: string; address: string; tax_id: string; footer: string; account_codes: Record<string, string>; upi_vpa: string; upi_payee_name: string };

/** One place to pay: the QR code carries the UPI ID with the name of who is paid (screens-04-r4 F1). */
const UPI = [["upi_vpa", "upi_payee_name"]] as const;

const documentFields = (row: Billing | null) => ({ number_prefix: row?.number_prefix, bill_prefix: row?.bill_prefix,
  payment_instructions: row?.payment_instructions, legal_name: row?.legal_name, address: row?.address,
  tax_id: row?.tax_id, footer: row?.footer, upi_vpa: row?.upi_vpa, upi_payee_name: row?.upi_payee_name });

export function BillingDocumentsSettings({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const key = ["billing-policy", makerspaceId];
  const path = `/admin/makerspace/${makerspaceId}/billing-settings`;
  const policy = useQuery({ queryKey: key, queryFn: () => staffRequest<Billing>(path), enabled: expanded });
  const { value: draft, loaded, set: setDraft, saved: savedDraft, reset: resetDraft, changedElsewhere } = useServerDraft<Billing | null>(policy.data ?? null, UPI);
  const { value: codes, loaded: loadedCodes, set: setCodes, saved: savedCodes, reset: resetCodes } = useServerDraft(JSON.stringify(policy.data?.account_codes ?? {}, null, 2));
  const save = useMutation({
    mutationFn: async () => {
      let account_codes: unknown;
      try { account_codes = JSON.parse(codes); } catch {
        throw new Error(t`The account codes are not valid JSON. Check the braces and quotes, for example {"income": "4000"}.`);
      }
      return staffRequest<Billing>(path, { method: "PATCH", body: JSON.stringify(await groupedChanges(
        { ...documentFields(draft), account_codes }, { ...documentFields(loaded), account_codes: JSON.parse(loadedCodes) as unknown }, UPI,
        async () => { const now = (await policy.refetch({ throwOnError: true })).data!; return { ...documentFields(now), account_codes: now.account_codes }; })) });
    },
    onMutate: () => ({ draft, codes }),
    onSuccess: (data, _sent, sent) => { client.setQueryData(key, data); savedDraft(sent.draft, data); savedCodes(sent.codes); void client.invalidateQueries({ queryKey: ["operations-report", "accounting-journal"] }); },
  });
  return <SettingsRow label={t`Billing documents and accounting`} helper={t`Gross-only documents. Settings apply to newly issued bills, receipts and credit notes.`}><div className="@container grid min-w-0 gap-4">


    <button className="desk-button mt-2" type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{t`Configure documents`}</button>
    {expanded ? <SettingsQueryState query={policy} resource={t`receipt settings`}><>
      {policy.isLoading ? <LogoLoader label={t`Loading billing settings…`} size={48} className="min-h-16 py-3" /> : null}
      {policy.error || save.error ? <p role="alert" className="text-danger">{(policy.error || save.error)?.message}</p> : null}
      {draft ? <form className="mt-3 grid gap-3" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
        {([ ["number_prefix", t`Number prefix`, 32], ["bill_prefix", t`Bill prefix`, 32], ["legal_name", t`Issuer name`, 150], ["address", t`Issuer address`, 1000], ["tax_id", t`Issuer identifier (no tax calculation)`, 64], ["footer", t`Footer`, 1000], ["upi_vpa", t`UPI ID for the payment QR (name@bank)`, 255], ["upi_payee_name", t`UPI payee name`, 50] ] as const).map(([name, label, length]) =>
          <Field key={name} label={label}><input className="desk-input" maxLength={length} value={draft[name]} onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} /></Field>)}
        <Field label={t`Payment instructions`}><textarea className="desk-input" rows={4} maxLength={2000} value={draft.payment_instructions} onChange={event => setDraft({ ...draft, payment_instructions: event.target.value })} /></Field>
        <Field label={t`Accounting account codes (JSON)`}><textarea className="desk-input code-text" rows={6} value={codes} onChange={(event) => setCodes(event.target.value)} /></Field>
        <p className="text-xs text-muted">{t`Defaults: income 4000, cash 1000, online 1010, loan-deposit liability 2100. Override individual payment subject types as needed.`}</p>
        <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
        <SettingsEditorActions dirty={Boolean(draft && policy.data && (JSON.stringify(draft) !== JSON.stringify(loaded) || codes !== loadedCodes))} onDiscard={() => { resetDraft(); resetCodes(); }} pending={save.isPending} disabled={save.isPending} />
        {save.isSuccess ? <LiveStatus>{t`Document settings saved.`}</LiveStatus> : null}
      </form> : null}
    </></SettingsQueryState> : null}
  </div></SettingsRow>;
}
