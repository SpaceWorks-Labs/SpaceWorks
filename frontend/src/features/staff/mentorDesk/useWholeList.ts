import { useQuery } from '@tanstack/react-query'
import { sessionScope, useClearDeniedQuery } from '../eventProgramme/sessionScope'
import { basePath, programmeKey, requestFor, useVisible } from '../../events/contributions/api'
import { parsePage, type Aggregate, type EventScope, type Page } from '../../events/contributions/types'

const MAX_PAGES = 40

/** Every row of one organiser list, for a picker that must offer all of them and not the first 24. */
export function useWholeList<T extends Aggregate>(scope: EventScope, path: string, enabled = true, { filters = {}, live = false }: {
  filters?: Record<string, string>; live?: boolean
} = {}) {
  const visible = useVisible()
  const extra = new URLSearchParams(filters).toString()
  const key = [...programmeKey(scope, 'admin'), path, 'whole', extra, ...sessionScope()]
  const query = useQuery({ queryKey: key, enabled, gcTime: 0, retry: false, refetchInterval: live && visible ? 15_000 : false,
    queryFn: async () => {
      const rows: T[] = []
      for (let page = 1; page <= MAX_PAGES; page += 1) {
        const next = parsePage(await requestFor('admin')<Page<T>>(`${basePath(scope, 'admin')}${path}?page=${page}${extra ? `&${extra}` : ''}`))
        rows.push(...next.results)
        if (!next.next) break
      }
      return rows
    } })
  const denied = useClearDeniedQuery(query.error, key)
  return { ...query, data: denied ? undefined : query.data }
}
