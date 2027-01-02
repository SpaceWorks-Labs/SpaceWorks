import { ph, t } from "@lingui/core/macro";
import { ErrorText } from "../../components/ui";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { useState, type ComponentProps } from "react";
import { useSearchParams } from "react-router-dom";

import { PricePreview } from "../payments/PricePreview";

import { AdmissionJoin } from "./AdmissionJoin";
import { JoinGroupings } from "./JoinGroupings";
import { JoinUnitNotice } from "./JoinUnitNotice";
import { useInviteLink, usePublicPlans } from "./joinPlansApi";
import { usePublicUnits } from "./joinUnitsApi";

/** Loads the listed plans, the page's `?invite=` link and (parity O-B1) its `?unit=` unit for the join form (X8, X11). */
type Props = Omit<ComponentProps<typeof AdmissionJoin>, "plans" | "invite" | "inviteCode" | "unitSlot" | "checkSlot"> & { slug: string };

function groupingErrors(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object") return {};
  return Object.fromEntries(Object.entries(raw).map(([id, message]) => [id, String(Array.isArray(message) ? message[0] : message)]));
}

export function AdmissionJoinWithPlans(props: Props) {
  return <ScopedAdmissionJoin key={props.slug} {...props} />;
}

function ScopedAdmissionJoin({ slug, onJoin, ...props }: Props) {
  const [search] = useSearchParams();
  const inviteCode = search.get("invite") ?? "";
  const linkCode = (search.get("unit") ?? "").trim().toUpperCase();
  const [unitCode, setUnitCode] = useState(linkCode);
  const [groupingValues, setGroupingValues] = useState<Record<string, number>>({});
  const [missing, setMissing] = useState<Record<string, string>>({});
  // The server names the same dimensions ({"grouping_values": {"<id>": message}}); an answer changed since clears it.
  const [settledError, setSettledError] = useState<unknown>(null);
  const refused = props.error instanceof StructuredApiError && props.error !== settledError ? groupingErrors(props.error.body.grouping_values) : {};
  const checkGroupings = () => {
    const next = Object.fromEntries((props.settings.groupings ?? []).filter(item => item.required && !groupingValues[String(item.id)])
      .map(item => [String(item.id), t`Choose ${ph({ dimensionName: item.name })} to continue.`]));
    setMissing(next);
    return !Object.keys(next).length;
  };
  const plans = usePublicPlans(slug);
  const invite = useInviteLink(slug, inviteCode);
  const units = usePublicUnits(slug, unitCode);
  // A chosen unit narrows the plans to those offered in it (plan_ids is null without a resolved unit).
  const planIds = units.data?.selected?.code === unitCode ? units.data.plan_ids : null;
  const listed = (plans.data ?? []).filter(plan => !planIds || planIds.includes(plan.id));
  const chosenCode = units.data?.selected?.code === unitCode ? unitCode : "";
  const failed = [plans, invite, units].filter(query => query.isError);
  return <>{failed.length ? <ErrorText message={t`Could not load the membership options.`}
    onRetry={failed.some(query => isRetryable(query.error)) ? () => {
      for (const query of failed) if (isRetryable(query.error)) void query.refetch();
    } : undefined} /> : null}
  <div hidden={failed.length > 0}><AdmissionJoin {...props} plans={listed} invite={invite.data ?? null} inviteCode={inviteCode} checkSlot={checkGroupings}
    preview={planId => <PricePreview makerspaceSlug={slug} request={{ domain: "membership", joining: true, plan_id: planId }} />}
    onJoin={(answers, join) => onJoin(answers, { ...join, ...(chosenCode ? { unit_code: chosenCode } : {}),
      ...(Object.keys(groupingValues).length ? { grouping_values: groupingValues } : {}) })}
    unitSlot={<>
      {units.data ? <JoinUnitNotice data={units.data} code={unitCode} linkCode={linkCode}
        settling={units.isPlaceholderData || units.isFetching} onChange={setUnitCode} /> : null}
      <JoinGroupings dimensions={props.settings.groupings ?? []} value={groupingValues} errors={{ ...refused, ...missing }}
        onChange={next => { setGroupingValues(next); setMissing({}); setSettledError(props.error); }} />
    </>} /></div></>;
}
