import { currencyExponent } from "../../lib/money";
import { t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { amountProblem, enteredAmount, typedAmount } from "../../lib/decimalAmount";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useStaffGet } from "./panels/shared";
import { LiveStatus } from "../../components/ui/LiveStatus";

// The six loan fields of `MakerspacePaymentSettings` (backend `models_settings.py`), exposed
// through the same `/payment-settings` endpoint as the Stripe credentials. Money fields are
// major-unit decimals like `Payment.amount`; zero means "not charged" and a zero cap means
// "no cap". `loan_deposit_blocks_issue` turns a raised-and-payable-later deposit into a gate
// that the issue workflow checks before the QR/evidence Hard Rules (409 `deposit_required`).
export type LoanSettings = {
  loan_deposit_mode: "none" | "fixed" | "per_product";
  loan_deposit_amount: string;
  loan_late_fee_per_day: string;
  loan_late_fee_cap: string;
  loan_grace_days: number;
  loan_deposit_blocks_issue: boolean;
  /** The space currency; the amounts below are in it. */
  default_currency?: string;
};

type LoanForm = {
  loan_deposit_mode: LoanSettings["loan_deposit_mode"];
  loan_deposit_amount: string;
  loan_late_fee_per_day: string;
  loan_late_fee_cap: string;
  loan_grace_days: string;
  loan_deposit_blocks_issue: boolean;
};

const modes = (): [LoanSettings["loan_deposit_mode"], string][] => [
  ["none", t`No deposit`],
  ["fixed", t`Fixed amount per loan`],
  ["per_product", t`Sum of product deposits`],
];

/** The typed amount as the dot decimal the server takes; a decimal comma is fine (screens-01b F33). */
const money = (typed: string, currency: string, stored?: string) => enteredAmount(typed, stored, currencyExponent(currency));

/** Field-level problems, keyed by form field; an empty object means the form is valid. */
export function validateLoanForm(form: LoanForm, currency = "usd", stored?: LoanSettings): Partial<Record<keyof LoanForm, string>> {
  const problems: Partial<Record<keyof LoanForm, string>> = {};
  for (const key of ["loan_deposit_amount", "loan_late_fee_per_day", "loan_late_fee_cap"] as const) {
    // F32: the deposit box is switched off unless the mode is "fixed", so what it holds cannot block Save then.
    if (key === "loan_deposit_amount" && form.loan_deposit_mode !== "fixed") continue;
    if (money(form[key], currency, stored?.[key]) === null) problems[key] = amountProblem(currency);
  }
  if (!/^\d+$/.test(form.loan_grace_days.trim())) problems.loan_grace_days = t`Enter a whole number of days (0 or more).`;
  if (!modes().some(([mode]) => mode === form.loan_deposit_mode)) problems.loan_deposit_mode = t`Choose a deposit mode.`;
  return problems;
}

function toForm(settings: LoanSettings): LoanForm {
  const shown = (amount: string) => typedAmount(amount, currencyExponent(settings.default_currency ?? "usd"));
  return {
    loan_deposit_mode: settings.loan_deposit_mode,
    loan_deposit_amount: shown(settings.loan_deposit_amount),
    loan_late_fee_per_day: shown(settings.loan_late_fee_per_day),
    loan_late_fee_cap: shown(settings.loan_late_fee_cap),
    loan_grace_days: String(settings.loan_grace_days),
    loan_deposit_blocks_issue: settings.loan_deposit_blocks_issue,
  };
}

const EMPTY: LoanForm = {
  loan_deposit_mode: "none",
  loan_deposit_amount: "0.00",
  loan_late_fee_per_day: "0.00",
  loan_late_fee_cap: "0.00",
  loan_grace_days: "0",
  loan_deposit_blocks_issue: false,
};

/** Render only when the `payments.loans` feature is on; the parent owns that check. With
 * `charges.pricing` on, the same columns are edited in Settings > Pricing > Inventory instead. */
export function MakerspaceLoanSettings({ makerspaceId, pricingOn = false }: { makerspaceId: number; pricingOn?: boolean }) {
  if (pricingOn) {
    return <SettingsRow label={t`Loans`} helper={t`Money charged for loans is set with the other prices.`}>
      <p className="text-sm text-ink">{t`Deposit, late fee and rental are set in Settings > Pricing > Inventory.`}</p>
    </SettingsRow>;
  }
  return <LoanSettingsEditor makerspaceId={makerspaceId} />;
}

function LoanSettingsEditor({ makerspaceId }: { makerspaceId: number }) {
  const queryClient = useQueryClient();
  const queryKey = ["payment-settings", makerspaceId];
  const path = `/admin/makerspace/${makerspaceId}/payment-settings`;
  const settings = useStaffGet<LoanSettings>(queryKey, path);
  const [form, setForm] = useState<LoanForm>(EMPTY);
  const [problems, setProblems] = useState<Partial<Record<keyof LoanForm, string>>>({});
  useEffect(() => {
    if (settings.data) setForm(toForm(settings.data));
  }, [settings.data]);

  const spaceCurrency = settings.data?.default_currency ?? "usd";
  const save = useMutation({
    mutationFn: () =>
      staffRequest<LoanSettings>(path, {
        method: "PATCH",
        body: JSON.stringify({
          loan_deposit_mode: form.loan_deposit_mode,
          loan_deposit_amount: money(form.loan_deposit_amount, spaceCurrency, settings.data?.loan_deposit_amount) ?? settings.data?.loan_deposit_amount,
          loan_late_fee_per_day: money(form.loan_late_fee_per_day, spaceCurrency, settings.data?.loan_late_fee_per_day),
          loan_late_fee_cap: money(form.loan_late_fee_cap, spaceCurrency, settings.data?.loan_late_fee_cap),
          loan_grace_days: Number(form.loan_grace_days.trim()),
          loan_deposit_blocks_issue: form.loan_deposit_blocks_issue,
        }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey }),
  });
  const set = <K extends keyof LoanForm>(key: K, value: LoanForm[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setProblems((current) => ({ ...current, [key]: undefined }));
    // F24: "Saved" belongs to the values that were saved, not to the next edit.
    save.reset();
  };
  const submit = () => {
    if (!settings.data || save.isPending) return;
    const next = validateLoanForm(form, spaceCurrency, settings.data);
    setProblems(next);
    if (!Object.keys(next).length) save.mutate();
  };
  const busy = settings.isLoading || save.isPending;
  const currency = settings.data?.default_currency?.toUpperCase();
  const depositOn = form.loan_deposit_mode !== "none";
  const errors = placeFieldErrors(save.error, Object.keys(EMPTY));
  const issueError = errors.on("loan_deposit_blocks_issue");

  return (
    <SettingsQueryState query={settings} resource={t`loan`}><SettingsRow label={t`Loans`} helper={t`Deposits are raised when a request is issued; late fees accrue per day after the grace period once a loan is overdue.`}><form
      className="@container mt-4 rounded-md border border-line bg-surface p-3"

      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >


      <div className="mt-3 grid gap-2 @md:grid-cols-2">
        <Field label={t`Deposit mode`} error={problems.loan_deposit_mode ?? errors.on("loan_deposit_mode")}>
          <select
            className="desk-input"
            value={form.loan_deposit_mode}
            disabled={busy}
            onChange={(event) => set("loan_deposit_mode", event.target.value as LoanForm["loan_deposit_mode"])}
          >
            {modes().map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field
          label={currency ? t`Deposit amount (${currency})` : t`Deposit amount`}
          hint={form.loan_deposit_mode === "per_product" ? t`Ignored: each product's own deposit is summed.` : undefined}
          error={problems.loan_deposit_amount ?? errors.on("loan_deposit_amount")}
        >
          <input
            className="desk-input"
            inputMode="decimal"
            value={form.loan_deposit_amount}
            disabled={busy || form.loan_deposit_mode !== "fixed"}
            onChange={(event) => set("loan_deposit_amount", event.target.value)}
          />
        </Field>
        <Field label={t`Late fee per day`} error={problems.loan_late_fee_per_day ?? errors.on("loan_late_fee_per_day")}>
          <input
            className="desk-input"
            inputMode="decimal"
            value={form.loan_late_fee_per_day}
            disabled={busy}
            onChange={(event) => set("loan_late_fee_per_day", event.target.value)}
          />
        </Field>
        <Field label={t`Late fee cap`} hint={t`0 means no cap.`} error={problems.loan_late_fee_cap ?? errors.on("loan_late_fee_cap")}>
          <input
            className="desk-input"
            inputMode="decimal"
            value={form.loan_late_fee_cap}
            disabled={busy}
            onChange={(event) => set("loan_late_fee_cap", event.target.value)}
          />
        </Field>
        <Field label={t`Grace days`} hint={t`Days past the due date before late fees start.`} error={problems.loan_grace_days ?? errors.on("loan_grace_days")}>
          <input
            className="desk-input"
            inputMode="numeric"
            value={form.loan_grace_days}
            disabled={busy}
            onChange={(event) => set("loan_grace_days", event.target.value)}
          />
        </Field>
        <label className="min-h-11 flex items-start gap-3 self-end text-sm text-ink">
          <input
            className="mt-1 h-4 w-4"
            type="checkbox"
            checked={form.loan_deposit_blocks_issue}
            aria-invalid={Boolean(issueError)}
            aria-describedby={issueError ? "loan-deposit-blocks-issue-error" : undefined}
            disabled={busy || !depositOn}
            onChange={(event) => set("loan_deposit_blocks_issue", event.target.checked)}
          />
          <span>
            <span className="font-semibold">{t`Deposit blocks issue`}</span>
            <span className="block text-xs text-muted">{t`When on, staff cannot issue a loan until its deposit is paid; the handover is refused with a deposit-required message.`}</span>
            {issueError ? <span className="block text-xs text-danger" id="loan-deposit-blocks-issue-error">{issueError}</span> : null}
          </span>
        </label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <SettingsEditorActions dirty={JSON.stringify(form) !== JSON.stringify(settings.data ? toForm(settings.data) : EMPTY)} onDiscard={() => { setForm(settings.data ? toForm(settings.data) : EMPTY); setProblems({}); }} pending={save.isPending} disabled={busy} />
        {save.isSuccess && !save.isPending ? <LiveStatus as="span" className="text-xs text-muted">{t`Saved.`}</LiveStatus> : null}
      </div>
      {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
    </form></SettingsRow></SettingsQueryState>
  );
}
