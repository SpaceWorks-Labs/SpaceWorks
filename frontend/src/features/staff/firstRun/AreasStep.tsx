import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { LogoLoader } from "../../../components/LogoLoader";
import { ConfirmDialog, ErrorText } from "../../../components/ui";
import type { SetupArea, SetupAreas } from "../../../generated/api";
import { openWorkLines, type WithOpenWork } from "../modules/openWork";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import type { Makerspace } from "../panels/shared";
import { agreementBody, agreementIn, liftsStaffLimits, type LimitAgreement } from "../units/limitRelease";
import type { StepStatus } from "./FirstRunSteps";

type AreaKey = SetupArea["key"];

function areaText(key: AreaKey): [label: string, line: string] {
  switch (key) {
    case "inventory": return [t`Inventory and lending`, t`List your tools and lend them out, with due dates and reminders.`];
    case "machines": return [t`Machines`, t`Show your machines, keep their upkeep in order and take jobs such as 3D prints.`];
    case "events": return [t`Events`, t`Publish workshops and meetups, and take registrations.`];
    case "bookings": return [t`Bookings`, t`Let people reserve rooms and other spaces.`];
    case "membership": return [t`Membership`, t`Plans, renewals, member cards and each member's own page.`];
    case "payments": return [t`Online payments`, t`Take card payments through your own Stripe or Razorpay account.`];
    case "reports": return [t`Reports`, t`See and export figures about your space.`];
    case "chat": return [t`Chat alerts`, t`Send staff alerts to Telegram, Slack, Mattermost or Discord.`];
  }
}

/** What each area switches off that members can still have something open in. */
const AREA_SWITCHES: Partial<Record<AreaKey, string[]>> = {
  inventory: ["request_workflow"], machines: ["machines"], events: ["events"], bookings: ["bookings"],
};

/** The areas a space runs, one line each; the server switches the right modules and features for them (persona-fx-setup F1). */
export function AreasStep({ makerspace, onSaved, onStatus }: { makerspace: Makerspace; onSaved: () => void; onStatus?: (status: StepStatus) => void }) {
  const client = useQueryClient();
  const path = `/admin/makerspace/${makerspace.id}/setup-areas`;
  const areas = useQuery({ queryKey: ["setup-areas", makerspace.id], queryFn: () => staffRequest<SetupAreas & WithOpenWork>(path) });
  // Only what this person ticked or unticked: a list that is read again brings the others' changes and keeps these.
  const [changes, setChanges] = useState<Partial<Record<AreaKey, boolean>>>({});
  const [asking, setAsking] = useState(false);
  const listed = areas.data?.areas ?? [];
  const shown = listed.filter(area => area.on).map(area => area.key);
  const picked = listed.filter(area => changes[area.key] ?? area.on).map(area => area.key);
  const leaving = shown.filter(key => !picked.includes(key));
  const save = useMutation({
    mutationFn: (agreed?: LimitAgreement) => staffRequest<SetupAreas>(path, { method: "POST", body: JSON.stringify({ areas: picked, shown, ...agreementBody(agreed) }) }),
    onSuccess: saved => {
      client.setQueryData(["setup-areas", makerspace.id], saved);
      for (const queryKey of [["setup-state", makerspace.id], ["modules", makerspace.id], ["makerspace-settings", makerspace.id], ["staff", "makerspaces"], ["makerspaces"]]) {
        void client.invalidateQueries({ queryKey });
      }
      onSaved();
    },
    // Somebody else changed the areas (409): show the list as it is now, so nothing they switched on goes off unseen.
    onError: error => { if (error instanceof StructuredApiError && error.code === "stale_version") void areas.refetch({ cancelRefetch: false }); },
  });
  const { isPending } = save;
  const blocked = !areas.isSuccess;
  useEffect(() => { onStatus?.({ pending: isPending, blocked }); }, [onStatus, isPending, blocked]);
  if (areas.isPending) return <LogoLoader label={t`Loading areas…`} size={48} className="min-h-16 py-3" />;
  if (areas.error) return <ErrorText message={t`Couldn't load the areas. Skip this step and choose them later in Settings › Areas & add-ons.`}
    onRetry={isRetryable(areas.error) ? () => void areas.refetch() : undefined} />;
  const lifts = liftsStaffLimits(save.error) ? save.error : null;
  const submit = () => {
    if (isPending) return;
    if (leaving.length) setAsking(true); else save.mutate(undefined);
  };
  const names = leaving.map(key => areaText(key)[0]).join(", ");
  const stillOpen = openWorkLines(areas.data.open_work, leaving.flatMap(key => AREA_SWITCHES[key] ?? []));
  return <form id="first-run-step" className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
    <fieldset disabled={isPending} className="grid min-w-0 gap-2">
      <legend className="sr-only">{t`Areas of your space`}</legend>
      {areas.data.areas.map(area => {
        const [label, line] = areaText(area.key);
        return <label key={area.key} className="flex min-h-11 items-start gap-3 rounded-lg border border-line p-3 text-sm">
          <input type="checkbox" className="mt-1" checked={picked.includes(area.key)} disabled={area.needs_administrator}
            onChange={event => { const on = event.target.checked; setChanges(old => ({ ...old, [area.key]: on })); }} />
          <span className="grid gap-1"><span className="font-semibold text-ink">{label}</span><span className="text-muted">{line}</span>
            {area.needs_administrator ? <span className="text-warn-ink">{t`Only the platform administrator can switch this on.`}</span> : null}</span>
        </label>;
      })}
    </fieldset>
    <p className="text-sm text-muted">{t`Fine-tune each area later in Settings › Areas & add-ons.`}</p>
    {save.error && !lifts ? <ErrorText message={save.error.message} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
    <ConfirmDialog open={asking} title={t`Switch off ${ph({ names })}?`} confirmLabel={t`Switch off and save`}
      message={[...stillOpen, t`Its pages disappear from your public site and the staff console, for everybody. The data is kept, and it all comes back when you switch it on again.`].join(" ")}
      onCancel={() => setAsking(false)} onConfirm={() => { setAsking(false); save.mutate(undefined); }} />
    <ConfirmDialog open={Boolean(lifts)} title={t`Let limited staff see every member?`} message={lifts?.message ?? ""} confirmLabel={t`Save areas`}
      onCancel={() => save.reset()} onConfirm={() => { if (lifts) save.mutate(agreementIn(lifts)); }} />
  </form>;
}
