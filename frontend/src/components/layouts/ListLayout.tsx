import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { ActionControl, BulkActionToolbar, Callout, PageHeader, Pagination, StatCard, Tabs } from "../ui";
import type { Action, CalloutProps, EmptyProps, PageHeaderProps, Stat, Tab } from "../ui";
import { LayoutFrame, QueryContent } from "./LayoutFrame";
import { ListFilters, type ListFiltersProps } from "./ListFilters";
import { useBarRoom } from "../ui/useBarRoom";
import { useStepBackPage, type PagedQuery } from "../../lib/useStepBackPage";
import { StaggerGroup } from "./StaggerGroup";
import type { LayoutProps } from "./types";

export type ListLayoutProps = LayoutProps & {
  header: PageHeaderProps;
  callout?: CalloutProps;
  stats?: Stat[];
  tabs?: Tab[];
  activeTab?: string;
  onTabChange?: (key: string) => void;
  stickyPrimaryOnMobile?: boolean;
  filters?: ListFiltersProps;
  body: { kind: "rows"; rows: ReactNode } | { kind: "table"; table: ReactNode };
  bulkBar?: { count: number; primary?: Action; actions: Action[]; onClear: () => void };
  empty: EmptyProps;
  filteredEmpty?: EmptyProps;
  /** Caller knows whether its query has active filters, including URL-only filters. */
  filtered?: boolean;
  /** Pass it also while there is no data: a page that failed needs its way back (screens-06-r3 F1). */
  pagination?: { page: number; pageSize: number; count: number; onChange: (page: number) => void;
    /** The page's own query: when that page no longer exists the list steps back by itself. `null` only where the caller's
     *  hook already does so (`usePaginatedQuery`, `useStepBackPage`) or where every row is loaded at once. */
    query: PagedQuery | null;
    /** With the page in the address: `list.replacePage`, so the browser's Back does not return to the page that is gone. */
    onGone?: (page: number) => void };
  rail?: ReactNode;
  detail?: ReactNode;
};

const NO_QUERY: PagedQuery = { error: null, isSuccess: false };
const ignore = () => undefined;

export function ListLayout({ header, callout, stats = [], tabs, activeTab, onTabChange, stickyPrimaryOnMobile, filters, body, bulkBar,
  empty, filteredEmpty, filtered, pagination, rail, detail, standalone, width, ...given }: ListLayoutProps) {
  const leaving = useStepBackPage(pagination?.query ?? NO_QUERY, pagination?.page ?? 1, pagination?.onGone ?? pagination?.onChange ?? ignore);
  const query = leaving ? { ...given, state: { status: "loading" } as const } : given;
  const bar = useBarRoom(Boolean(bulkBar?.count) && query.state.status === "ready");
  const hasFilters = filtered ?? Boolean(filters?.search?.value || filters?.chips?.length);
  const panel = <>
      {filters ? <ListFilters {...filters} /> : null}
      <QueryContent {...query} empty={hasFilters && filteredEmpty ? filteredEmpty : empty}>
        <div className={rail ? "sw-columns" : "min-w-0"}>
          <div className={`grid min-w-0 content-start gap-6 ${bulkBar?.count ? "sw-bar-room" : ""}`}>
            {bulkBar?.count ? <div ref={bar} className="sw-selection-bar fixed inset-x-[max(1rem,env(safe-area-inset-left))] bottom-[calc(var(--shell-bottom-offset,0px)+var(--shell-safe-bottom,env(safe-area-inset-bottom))+1rem)] z-20 md:sticky md:inset-x-auto md:bottom-auto md:top-[calc(var(--shell-top-offset,0px)+0.5rem)] md:z-10">
              <BulkActionToolbar selectedCount={bulkBar.count} onClear={bulkBar.onClear}
                actions={<>{bulkBar.primary ? <ActionControl action={bulkBar.primary} primary /> : null}{bulkBar.actions.map(action => <ActionControl key={action.label} action={action} />)}</>} />
            </div> : null}
            <div className="min-w-0">{body.kind === "rows" ? <StaggerGroup className="grid gap-3">{body.rows}</StaggerGroup> : body.table}</div>
            {pagination ? <Pagination page={pagination.page} pageSize={pagination.pageSize} count={pagination.count} onChange={pagination.onChange} totalPages={Math.ceil(pagination.count / Math.max(1, pagination.pageSize))} /> : null}
          </div>
          {rail ? <aside aria-label={t`List activity`} className="min-w-0">{rail}</aside> : null}
        </div>
      </QueryContent>
      {/* F5: a later page that failed (often because its last row went) keeps a way back to the previous page. */}
      {query.state.status === "error" && pagination && pagination.page > 1
        ? <Pagination page={pagination.page} onChange={pagination.onChange} /> : null}
  </>;
  return <LayoutFrame standalone={standalone} width={width}>
    <PageHeader {...header} stickyPrimaryOnMobile={stickyPrimaryOnMobile ?? header.stickyPrimaryOnMobile} />
    <div className="grid min-w-0 gap-6">
      {callout ? <Callout {...callout} /> : null}
      {query.state.status === "ready" && stats.length ? <StaggerGroup className="sw-stats">{stats.slice(0, 4).map(stat => <StatCard key={stat.label} {...stat} />)}</StaggerGroup> : null}
      {tabs?.length ? <Tabs tabs={tabs} activeKey={activeTab ?? tabs[0].key} onChange={onTabChange}>{panel}</Tabs> : panel}
    </div>
    {detail}
  </LayoutFrame>;
}
