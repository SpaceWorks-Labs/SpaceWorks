import { ph, t } from "@lingui/core/macro";
import { machineRefusalText } from "../../machineRefusals";
import { machineStatusLabel } from "./machineStatusLabel";
import { ListRow, PagePager, RelativeTime, StatusPill } from "../../../../components/ui";
import { MachineTabContent } from "./MachineTabContent";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { addMachineErrorLog, collectionResults, getMachineErrorLogs, machineKeys } from "../../machinesApi";
import { BoxArt } from "../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../lib/unsavedWork";
import { useStepBackPage } from "../../../../lib/useStepBackPage";

export function ErrorsTab({ machineId, canOperate }: { machineId: number; canOperate: boolean }) {
  const queryClient = useQueryClient();
  const [severity, setSeverity] = useState("error");
  const [message, setMessage] = useState("");
  useUnsavedWork(message !== "");
  const [page, setPage] = useState(1);
  // The error log is paged (24 a page, newest first, decision 2096); the page is part of the key.
  const logs = useQuery({
    queryKey: [...machineKeys.errors(machineId), page],
    queryFn: () => getMachineErrorLogs(machineId, page),
    placeholderData: keepPreviousData,
  });
  const items = collectionResults(logs.data);
  useStepBackPage({ ...logs, data: { results: items } }, page, setPage);
  const pageInfo = logs.data && !Array.isArray(logs.data) ? logs.data : undefined;
  const add = useMutation({
    mutationFn: () => addMachineErrorLog(machineId, {
      severity: severity.trim(),
      message: message.trim(),
    }),
    onSuccess: async () => {
      setMessage("");
      setPage(1);
      await queryClient.invalidateQueries({ queryKey: machineKeys.errors(machineId) });
    },
  });

  return (
    <section>
      <h3 className="title-section mb-3">{t`Error logs`}</h3>
      <MachineTabContent query={logs} resource={t`error logs`} empty={!items.length} message={t`No errors logged. Add a log when something needs attention.`}>
      <div className="grid gap-2">
        {items.map((entry) => (
          <ListRow key={entry.id} title={entry.message} meta={<>{entry.logged_by_username ? t`Logged by ${ph({ loggedByUsername: entry.logged_by_username })} · ` : ""}<RelativeTime date={entry.created_at} exact /></>}
            right={<StatusPill label={machineStatusLabel(entry.severity)} tone={entry.severity === "warning" ? "warn" : entry.severity === "info" ? "info" : "danger"} />} />
        ))}
      </div>
      <PagePager page={page} setPage={setPage} count={pageInfo?.count} next={pageInfo?.next} disabled={logs.isFetching} />
      </MachineTabContent>
      {canOperate ? (
        <form className="mt-3 grid gap-2" onSubmit={(event) => { event.preventDefault(); add.mutate(); }}>
          <label className="eyebrow grid gap-1">{t`Severity`}<select className="desk-input" value={severity}
              onChange={(event) => setSeverity(event.target.value)} required>
            <option value="error">{t`Error`}</option><option value="warning">{t`Warning`}</option><option value="info">{t`Info`}</option>
          </select>
          </label>
          <label className="eyebrow grid gap-1">{t`Message`}<textarea className="desk-input min-h-20" value={message}
              onChange={(event) => setMessage(event.target.value)} required />
          </label>
          <button className="desk-button-primary justify-self-start" type="submit"
            disabled={add.isPending || !severity.trim() || !message.trim()}>
            {add.isPending ? <><BoxArt size={16} mono />{t`Logging...`}</> : t`Add error log`}
          </button>
        </form>
      ) : null}
      {add.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{machineRefusalText(add.error)}</p> : null}
    </section>
  );
}
