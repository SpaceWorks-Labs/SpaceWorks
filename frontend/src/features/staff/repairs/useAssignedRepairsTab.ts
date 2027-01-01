import { filterTabsByEnabledModules } from "../staffTabs";
import { useWorkOrders } from "../panels/machine/workOrders/workOrdersApi";
import type { Makerspace } from "../panels/shared";

export const MY_WORK_ORDERS_QUERY = "assignee=me&status=open,in_progress,on_hold";

/**
 * Decision 2441: whoever has an assigned work order reaches the Repairs tab, also where the switches of
 * their own areas would hide it. Asks the "My jobs" list itself, so the server decides; RepairsPanel then
 * shows that list and nothing else. `wanted` keeps a link to the tab open while the answer is on its way.
 */
export function useAssignedRepairsTab(makerspace: Makerspace | undefined, roleTabs: readonly string[],
  shownTabs: string[], wanted: boolean): string[] {
  const hidden = Boolean(makerspace) && roleTabs.includes("repairs") && !shownTabs.includes("repairs");
  const mine = useWorkOrders(makerspace?.id ?? 0, MY_WORK_ORDERS_QUERY, hidden);
  const open = hidden && (mine.isPending ? wanted : Boolean(mine.data?.length));
  return open ? [...shownTabs, "repairs"] : shownTabs;
}

/** True when the Repairs tab is open to this actor only because an order is assigned to them. */
export function onlyAssignedOrders(makerspace: Makerspace, actions: readonly string[]) {
  return filterTabsByEnabledModules(["repairs"], makerspace, actions).length === 0;
}
