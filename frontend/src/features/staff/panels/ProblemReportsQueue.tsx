import { t } from "@lingui/core/macro";
import { useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";

import { ListLayout } from "../../../components/layouts";
import { staffRequest } from "../../../lib/api";
import type { Tab } from "../../../components/ui";
import { invalidateInventoryViews } from "../queryInvalidation";
import { opsQueryState } from "../opsPresentation";
import type { ProblemReport } from "./AccountabilityTypes";
import { ProblemReportCard } from "./ProblemReportCard";
import type { Makerspace } from "./shared";

export type ProblemReportsNav = { tabs?: Tab[]; activeTab?: string };

/** Open problem reports for the inventory area: listed and triaged by EDIT_INVENTORY holders. */
export function ProblemReportsQueue({ makerspace, nav = {} }: { makerspace: Makerspace; nav?: ProblemReportsNav }) {
  const queryClient = useQueryClient();
  // DRF page of 24, oldest first; the page rides in the key after the old one so prefix invalidation still matches.
  const [page, setPage] = useState(1);
  const queue = useQuery({ queryKey: ["problem-reports", makerspace.id, page], placeholderData: keepPreviousData,
    queryFn: () => staffRequest<{ count: number; results: ProblemReport[] }>(
      `/admin/makerspace/${makerspace.id}/problem-reports${page > 1 ? `?page=${page}` : ""}`) });
  const rows = queue.data?.results ?? [];
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["problem-reports", makerspace.id] });
    queryClient.invalidateQueries({ queryKey: ["accountability", makerspace.id] });
    queryClient.invalidateQueries({ queryKey: ["needs-fix-shelf", makerspace.id] });
    invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
  };
  return <ListLayout header={{ title: t`Problem reports`, subtitle: t`Borrowers' reports of a broken or missing tool. Triage each one.` }}
    {...nav} state={opsQueryState(queue, "problem reports")} isEmpty={!rows.length}
    pagination={queue.data ? { page, pageSize: 24, count: queue.data.count, onChange: setPage } : undefined}
    empty={{ message: t`No open problem reports.` }} stats={[{ label: t`Open problems`, value: queue.data?.count ?? rows.length }]}
    body={{ kind: "rows", rows: <>
      {rows.map(row => <ProblemReportCard key={row.id} row={row} makerspace={makerspace} onTriaged={refresh} />)}
    </> }} />;
}
