import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Field, SettingsRow, StatusPill } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { capabilityOn, featureEnabled } from "../../lib/features";
import { CurrencyChangeDialog, needsCurrencyConfirmation } from "./CurrencyChangeDialog";
import { MakerspaceLoanSettings } from "./MakerspaceLoanSettings";
import { PaymentCredentialFields, type CredentialDraft, type PaymentSettings, type Provider } from "./PaymentCredentialFields";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsQueryState } from "./SettingsQueryState";
import { type Makerspace, useStaffGet } from "./StaffPanels";
import { staffChargesOn } from "./useStaffChargesOn";
import { TestModeBadge } from "./paymentTestMode";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";

export function MakerspacePaymentSettings({ makerspace }: { makerspace: Makerspace }) {
  // #95: the provider and its credentials are the online rail, so without the `payments`
  // module only the loan rules show (the backend refuses rail writes with 404). Unknown
  // modules (an older payload) fail open, like the rest of the console.
  if (makerspace.enabled_modules !== undefined && !makerspace.enabled_modules.includes("payments")) {
    return staffChargesOn(makerspace, "loans")
      ? <MakerspaceLoanSettings makerspaceId={makerspace.id} pricingOn={capabilityOn(makerspace, "charges.pricing")} /> : null;
  }
  return <PaymentSettingsEditor key={makerspace.id} makerspace={makerspace} />;
}

function connectStatusText(status: string | undefined) {
  if (status === "pending") return t`Status: Pending`;
  if (status === "active") return t`Status: Active`;
  if (status === "restricted") return t`Status: Restricted`;
  if (status === "disconnected") return t`Status: Disconnected`;
  return t`Status: Not connected`;
}

function PaymentSettingsEditor({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const queryKey = ["payment-settings", makerspace.id];
  const path = `/admin/makerspace/${makerspace.id}/payment-settings`;
  const settings = useStaffGet<PaymentSettings>(queryKey, path);
  const [provider, setProvider] = useState<Provider>("stripe");
  const [draft, setDraft] = useState<CredentialDraft>({});
  const [currency, setCurrency] = useState("usd");

  useEffect(() => {
    if (settings.data) {
      setCurrency(settings.data.default_currency);
      setProvider(settings.data.provider);
    }
  }, [settings.data]);

  const refresh = () => Promise.all([
    queryClient.invalidateQueries({ queryKey }),
    // Both editors expose the same currency; refresh its other reader too.
    queryClient.invalidateQueries({ queryKey: ["makerspace-profile", makerspace.id] }),
  ]);
  const save = useMutation({
    mutationFn: (confirmReprice: boolean) => staffRequest<PaymentSettings>(path, {
      method: "PATCH",
      body: JSON.stringify({
        default_currency: currency,
        ...(confirmReprice ? { confirm_reprice: true } : {}),
        ...(provider !== settings.data?.provider ? { provider } : {}),
        ...draft,
      }),
    }),
    onSuccess: async () => { setDraft({}); await refresh(); },
  });
  const onboard = useMutation({
    mutationFn: () => staffRequest<{ authorize_url: string }>(`${path}/connect/onboard`, { method: "POST" }),
    onSuccess: ({ authorize_url }) => window.location.assign(requireUrl(safeExternalUrl(authorize_url), t`The payment provider address is invalid.`)),
  });
  const busy = settings.isLoading || save.isPending || onboard.isPending;
  const dirty = Boolean(Object.keys(draft).length
    || provider !== (settings.data?.provider ?? "stripe")
    || currency !== (settings.data?.default_currency ?? "usd"));

  // Loan tracking remains available even when the online rail is tombstoned.
  // #184: loan fees exist only while BOTH the charges master switch and charges.loans are on.
  const loans = featureEnabled(makerspace.enabled_features ?? [], "charges.loans") && capabilityOn(makerspace, "charges.enabled")
    ? <MakerspaceLoanSettings makerspaceId={makerspace.id} pricingOn={capabilityOn(makerspace, "charges.pricing")} /> : null;
  if ((settings.error as { status?: number } | null)?.status === 404) return loans;

  return <>
    <SettingsQueryState query={settings} resource={t`payment`}>
      <SettingsRow label={t`Online payments`} helper={t`Choose one provider for this makerspace. Saved credentials are encrypted and never displayed again. Credential changes require recent identity verification.`}>
        <div className="@container grid min-w-0 gap-4">
          <StatusPill label={settings.data?.effective_mode === "raw" ? t`Own credentials`
            : settings.data?.effective_mode === "connect" ? t`Stripe Connect` : t`Unavailable`}
            tone={settings.data?.effective_mode === "unavailable" ? "neutral" : "success"} />
          {/* Parity C20: read from the public key only (`pk_test_` / `rzp_test_`); null = cannot tell. */}
          {(settings.data as { test_mode?: boolean | null } | undefined)?.test_mode ? <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
            <TestModeBadge />{t`These are test keys. Members can try checkout, but no real money moves. Switch to live keys before taking payments.`}</p> : null}
          <Field label={t`Payment provider`}>
            <select className="desk-input" value={provider} disabled={busy}
              onChange={(event) => { setProvider(event.target.value as Provider); setDraft({}); }}>
              <option value="stripe">{t`Stripe`}</option>
              <option value="razorpay">{t`Razorpay`}</option>
            </select>
          </Field>
          <p className="text-sm text-muted">{t`Settle or close pending online collections before switching providers.`}</p>
          <PaymentCredentialFields provider={provider} settings={settings.data} draft={draft}
            onChange={setDraft} disabled={busy} />
          <Field label={t`Default payment currency`}>
            <input className="desk-input" maxLength={3} value={currency} disabled={busy}
              onChange={(event) => setCurrency(event.target.value.toLowerCase())} />
          </Field>
          <SettingsEditorActions dirty={dirty} onDiscard={() => {
            setDraft({}); setCurrency(settings.data?.default_currency ?? "usd");
            setProvider(settings.data?.provider ?? "stripe");
            save.reset();
          }} pending={save.isPending} disabled={busy} onSave={() => save.mutate(false)} />
          {provider === "stripe" && makerspace.platform_hosting ? (
            <div className="rounded-md border border-line bg-surface p-3">
              <p className="font-semibold text-ink">{t`Stripe Connect`}</p>
              <p className="text-sm text-muted">{connectStatusText(settings.data?.connect_status)}</p>
              <button type="button" className="desk-button-primary mt-2" disabled={busy || dirty} onClick={() => onboard.mutate()}>
                {settings.data?.connect_status === "unconnected" ? t`Connect Stripe` : t`Reconnect Stripe`}
              </button>
              <p className="mt-2 text-sm text-muted">{t`Own Stripe credentials take precedence. Clearing them restores an available Connect account.`}</p>
            </div>
          ) : null}
          {settings.error || (save.error && !needsCurrencyConfirmation(save.error)) || onboard.error ? (
            <p className="text-sm text-danger" role="alert">
              {(settings.error || save.error || onboard.error)?.message}
            </p>
          ) : null}
          <CurrencyChangeDialog error={save.error} pending={save.isPending} onCancel={() => save.reset()}
            onConfirm={() => save.mutate(true)} />
        </div>
      </SettingsRow>
    </SettingsQueryState>
    {loans}
  </>;
}
