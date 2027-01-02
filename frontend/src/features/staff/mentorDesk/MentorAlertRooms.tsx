import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MessageSquare } from 'lucide-react'
import { staffRequest } from '../../../lib/api'
import { StructuredApiError } from '../../../lib/api/errors'
import { Card, ErrorBlock } from '../../../components/ui'
import { LogoLoader } from '../../../components/LogoLoader'
import { commandErrorText } from '../../events/programmeCommandErrors'
import type { EventScope } from '../../events/contributions/types'
import { BoxArt } from '../../../components/BoxSpinner'
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useServerDraft } from "../../../lib/useServerDraft";

type Room = { id: number; label: string; channel: 'telegram' | 'slack' | 'discord' | 'mattermost'; is_active: boolean }
type Routes = { rooms: Room[]; destination_ids: number[] }
const CHANNEL: Record<Room['channel'], string> = { telegram: 'Telegram', slack: 'Slack', discord: 'Discord', mattermost: 'Mattermost' }

/** G9: which team chat rooms hear about new help requests while mentors are on shift. */
export function MentorAlertRooms({ scope }: { scope: EventScope }) {
  const client = useQueryClient()
  const key = ['mentor-alert-routes', scope.accountId, scope.makerspaceId, scope.eventId]
  const path = `/admin/events/${scope.eventId}/mentor-alert-routes/`
  const query = useQuery({ queryKey: key, queryFn: () => staffRequest<Routes>(path), retry: false })
  const { value: chosen, set: setChosen, saved } = useServerDraft<number[]>(query.data?.destination_ids ?? [])
  const save = useMutation({ mutationFn: (ids: number[]) => staffRequest<Routes>(path, { method: 'PUT', body: JSON.stringify({ destination_ids: ids }) }),
    onSuccess: (data, sent) => { client.setQueryData(key, data); saved(sent) } })
  // 404 while events.mentor_chat_alerts is off: the setting is simply not offered.
  if (query.error instanceof StructuredApiError && query.error.status === 404) return null
  if (query.error && !query.data) return <ErrorBlock error={query.error} resource={t`Chat alerts`} onRetry={() => void query.refetch()} />
  if (!query.data) return <LogoLoader label={t`Loading chat alerts…`} size={48} className="min-h-16 py-3" />
  const rooms = query.data.rooms
  return <Card><section aria-labelledby="mentor-alert-rooms" className="grid gap-3">
    <h4 id="mentor-alert-rooms" className="flex items-center gap-2 font-semibold"><MessageSquare aria-hidden="true" className="size-4" />{t`Chat alerts for new help requests`}</h4>
    <p className="text-sm text-muted">{t`Chosen rooms get a short message when a team asks for help and at least one mentor is on shift: the topic, the team name and a link to Mentor Desk. No buttons and no personal details. Quiet hours apply.`}</p>
    {rooms.length ? <fieldset className="grid gap-2"><legend className="sr-only">{t`Rooms`}</legend>{rooms.map(room => <label key={room.id} className="flex min-h-11 items-center gap-3 text-sm">
      <input type="checkbox" disabled={!room.is_active && !chosen.includes(room.id)} checked={chosen.includes(room.id)}
        onChange={event => setChosen(event.target.checked ? [...chosen, room.id] : chosen.filter(id => id !== room.id))} />
      <span>{room.is_active ? t`${ph({ room: room.label })} · ${ph({ app: CHANNEL[room.channel] })}` : t`${ph({ room: room.label })} · ${ph({ app: CHANNEL[room.channel] })} (switched off)`}</span></label>)}</fieldset>
      : <p className="text-sm">{t`This space has no chat rooms yet. Add one in notification settings first.`}</p>}
    {save.error ? <p role="alert" className="text-sm text-danger">{commandErrorText(save.error)}</p> : null}
    {save.isSuccess ? <LiveStatus className="text-sm">{t`Rooms saved.`}</LiveStatus> : null}
    {rooms.length ? <button type="button" className="desk-button justify-self-start" disabled={save.isPending} onClick={() => save.mutate(chosen)}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save rooms`}</button> : null}
  </section></Card>
}
