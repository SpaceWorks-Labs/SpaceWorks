import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, ListRow } from "../../../../components/ui";
import { staffRequest } from "../../../../lib/api";
import { UnitLimitNote, useUnitLimited } from "../../units/unitLimit";
import { useStaffGet } from "../shared";

type QueueSetting = { id: number | null; enabled: boolean };

export function PublicPrinterQueueSetup({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const path = `/admin/makerspaces/${makerspaceId}/machine-service/public-printer-queue`;
  const key = ["public-printer-queue-setting", makerspaceId];
  const setting = useStaffGet<QueueSetting>(key, path);
  const limited = useUnitLimited(makerspaceId); // one queue takes the requests of every unit
  const update = useMutation({
    mutationFn: (enabled: boolean) => staffRequest<QueueSetting>(path, {
      method: "POST", body: JSON.stringify({ enabled }),
    }),
    onSuccess: async (saved) => {
      client.setQueryData(key, saved);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["public-printer-queues"] }),
        client.invalidateQueries({ queryKey: ["public-machine-job-types"] }),
      ]);
    },
  });

  return <div className="mb-3 grid gap-2">
    <ListRow title={t`Public Requests queue`} right={setting.data && <label className="flex min-h-11 items-center gap-2">
      <input type="checkbox" role="switch" checked={setting.data.enabled} disabled={limited || update.isPending}
        onChange={event => update.mutate(event.target.checked)} />
      {t`Accept public print requests`}
    </label>} />
    {limited ? <UnitLimitNote /> : null}
    <ErrorBlock error={update.error ?? setting.error} />
  </div>;
}
