// Member-card settings: issuing, email, the public check page, and the design approval levels.
// Each switch saves on its own; the server checks the settings authority per key.
import { ph, t } from "@lingui/core/macro";
import { ErrorBlock } from "../../../../components/ui";
import { useMemberCardSettings, useSaveMemberCardSettings } from "./apiCards";
import { ApprovalLevels } from "./ApprovalLevels";
import type { MemberCardSettings } from "./types";
import { LogoLoader } from "../../../../components/LogoLoader";
import { isRetryable } from "../../../../lib/api/errors";
import { UnitLimitNote, useUnitLimited } from "../../units/unitLimit";

type Key = "auto_issue" | "email_on_issue" | "public_verify" | "verify_show_plan";

const ROWS: { key: Key; label: string; help: string }[] = [
  { key: "auto_issue", label: t`Issue a card when a membership starts`,
    help: t`New members get a card straight away. Existing members keep theirs.` },
  { key: "email_on_issue", label: t`Email the card when it is issued`,
    help: t`The holder gets their card as a PDF, or as PNG images if they chose that. Needs email to be on for this space.` },
  { key: "public_verify", label: t`Public check page`,
    help: t`A QR on the card opens a page that says whether the card is valid. It never shows the desk code.` },
  { key: "verify_show_plan", label: t`Show the plan on the check page`, help: t`Off shows only that the person is a member.` },
];

// What a stranger's card check shows is a whole-space rule (decision 2242).
const WHOLE_SPACE: readonly Key[] = ["public_verify", "verify_show_plan"];

export function SettingsTab({ makerspaceId }: { makerspaceId: number }) {
  const unitLimited = useUnitLimited(makerspaceId);
  const settings = useMemberCardSettings(makerspaceId);
  const save = useSaveMemberCardSettings(makerspaceId);
  if (settings.isLoading) return <LogoLoader size={48} className="min-h-48 py-3" />;
  if (settings.isError || !settings.data) return <ErrorBlock error={settings.error} resource={t`card settings`} onRetry={isRetryable(settings.error) ? () => void settings.refetch() : undefined} />;
  const values: MemberCardSettings = settings.data;
  return <div className="grid max-w-2xl gap-3">
    {save.error ? <ErrorBlock error={save.error} /> : null}
    <ul className="grid gap-2">
      {ROWS.map((row) => {
        const disabled = save.isPending || (row.key === "email_on_issue" && !values.email_available)
          || (row.key === "verify_show_plan" && !values.public_verify)
          || (unitLimited && WHOLE_SPACE.includes(row.key));
        return <li key={row.key} className="grid gap-2 rounded-control border border-line bg-panel p-3">
          <label className="flex min-h-11 items-start gap-3">
            <input type="checkbox" className="mt-1 h-5 w-5" checked={values[row.key]} disabled={disabled}
              onChange={(event) => save.mutate({ [row.key]: event.target.checked })} />
            <span className="grid gap-1"><span className="text-sm font-semibold text-ink">{row.label}</span>
              <span className="text-xs text-muted">{row.help}
                {row.key === "email_on_issue" && !values.email_available ? <span className="block">{t`Email is off for this space.`}</span> : null}</span></span>
          </label>
          {unitLimited && WHOLE_SPACE.includes(row.key) ? <UnitLimitNote /> : null}
        </li>;
      })}
    </ul>
    <ApprovalLevels makerspaceId={makerspaceId} />
    <p className="text-xs text-muted">{[t`The member number and its pattern are set under Membership settings.`,
      values.photo_cleanup_available ? t`Members can tidy their photo's background on the server.` : "",
      values.wallet_platforms.length ? t`Wallet passes: ${ph({ walletPlatforms: values.wallet_platforms.join(", ") })}.` : ""].filter(Boolean).join(" ")}</p>
  </div>;
}
