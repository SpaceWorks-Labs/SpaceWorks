import { ph, t } from "@lingui/core/macro";

import type { TypedManualUsageResponse } from "../../../../generated/api";
import { ListRow, RelativeTime, StatusBadge } from "../../../../components/ui";
import type { Machine } from "../../machinesApi";
import { machineStatusLabel } from "./machineStatusLabel";

/** `member_name` is newer than the generated types; an older server leaves it out. */
export type ManualUsageEntry = TypedManualUsageResponse & { member_name?: string };

/** Logged usage, one row each: which machine, for how long, who and when, so two entries can be told apart. */
export function ManualUsageRows({ entries, machines, amount }: {
  entries: ManualUsageEntry[]; machines: Machine[]; amount: (entry: ManualUsageEntry) => string;
}) {
  return <>{entries.map(entry => {
    const machine = machines.find(item => item.id === entry.machine_id)?.name;
    return <ListRow key={entry.id}
      title={[t`${ph({ minutes: entry.duration_minutes })} min`, machine].filter(Boolean).join(" · ")}
      meta={<>{[amount(entry), entry.outcome === "failed" ? t`${ph({ percent: entry.percent_complete })}% complete` : "", entry.member_name, entry.note].filter(Boolean).join(" · ")}
        {" · "}<RelativeTime date={entry.started_at ?? entry.created_at} exact /></>}
      right={<StatusBadge status={entry.outcome} label={machineStatusLabel(entry.outcome)} />} />;
  })}</>;
}
