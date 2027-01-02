import { ph, t } from "@lingui/core/macro";

import type { NotificationRulesResponse } from "./notificationRuleTypes";

type Props = {
  features: NotificationRulesResponse["features"];
  unchosen: string[];
  busy: boolean;
  onStop: (feature: string) => void;
};

/** The matrix shows an unticked e-mail box for these, yet a few messages are still sent: say which (2430). */
export function NotificationDefaultEmails({ features, unchosen, busy, onStop }: Props) {
  const messages: Record<string, string> = {
    payments: t`Refunds, settled price drops, and a refund that was paid out twice (to staff).`,
    members: t`Lost property claims, ended guardian consent and ID card decisions.`,
    events: t`A travel support step that could not be completed.`,
  };
  const shown = features.filter(feature => unchosen.includes(feature.key) && messages[feature.key]);
  if (!shown.length) return null;
  return (
    <div className="mt-3 rounded-md border border-line p-3 text-sm">
      <h5 className="font-semibold text-ink">{t`Sent by e-mail by default`}</h5>
      <p className="mt-1 text-muted">
        {t`These messages are e-mailed although the e-mail box is not ticked. A box you save for the feature applies instead, and so does switching the e-mail channel off.`}</p>
      <ul className="mt-2 space-y-2">
        {shown.map(feature => (
          <li key={feature.key} className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-ink"><strong>{feature.label}:</strong> {messages[feature.key]}</span>
            <button type="button" className="btn-secondary min-h-11" aria-disabled={busy || undefined}
              aria-label={t`Stop these e-mails for ${ph({ featureLabel: feature.label })}`}
              onClick={() => { if (!busy) onStop(feature.key); }}>{t`Stop these e-mails`}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
