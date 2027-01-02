import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from 'react'
import { staffRequestBlob } from '../../../lib/api'
import { saveStaffDownload } from '../../../lib/api/requests'
import { ErrorBlock } from '../../../components/ui'
import { OriginalVideo } from '../../events/hackathonSubmissions/OriginalVideo'
import type { Scope } from '../hackathonJudging/types'

export async function downloadProgrammeFile(path: string, filename: string) {
  await saveStaffDownload(path, filename)
}
/** Every click reaches the server's current assignment/track/conflict check. */
export function StaffProjectFiles({ scope, assetIds, purpose: _purpose, snapshotId: _snapshotId }: { scope: Scope; assetIds: number[]; purpose: 'judge' | 'sponsor'; snapshotId?: number }) {
  return <section className="grid gap-3" aria-label={t`Private project files`}><h3 className="font-semibold">{t`Project files`}</h3>
    {assetIds.length ? <table className="w-full text-left text-sm"><caption className="sr-only">{t`Files authorized for this assignment`}</caption>
      <thead><tr><th scope="col">{t`File`}</th><th scope="col">{t`Read`}</th></tr></thead><tbody>{assetIds.map((id, index) => <StaffFile key={id} eventId={scope.eventId} assetId={id} position={index + 1} />)}</tbody></table>
      : <p className="text-sm text-muted">{t`This project has no shared files.`}</p>}
  </section>
}
/** Files are counted within the project: a file name could name the team in a blind review. */
function StaffFile({ eventId, assetId, position }: { eventId: number; assetId: number; position: number }) {
  const [error, setError] = useState<unknown>(null), [pending, setPending] = useState(false), [original, setOriginal] = useState<Blob | null>(null)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const path = `/admin/events/${eventId}/assets/${assetId}/download/`
  async function open() {
    setError(null); setPending(true); controller.current?.abort(); controller.current = new AbortController()
    try { setOriginal(await staffRequestBlob(path, { signal: controller.current.signal })) }
    catch (cause) { if (!controller.current.signal.aborted) setError(cause) }
    finally { if (!controller.current.signal.aborted) setPending(false) }
  }
  return <tr><th scope="row" className="font-normal">{t`Project file ${ph({ position })}`}</th><td className="grid gap-3 p-2">
    <div className="flex flex-wrap gap-3"><button className="desk-button" disabled={pending} onClick={() => void open()}>{t`Open original file ${ph({ position })}`}</button>
      <button className="desk-button" disabled={pending} onClick={() => void downloadProgrammeFile(path, `project-file-${position}`).catch(setError)}>{t`Download original file ${ph({ position })}`}</button></div>
    {original && /^video\//.test(original.type) ? <OriginalVideo bytes={original.size} playable={/^(video\/(mp4|webm))$/.test(original.type)}
      label={t`Project demonstration ${ph({ position })}`} load={async () => original} download={() => void downloadProgrammeFile(path, `project-file-${position}`).catch(setError)} />
      : original ? <p className="text-sm text-muted">{t`This original is available as a download. Its maker editor can open the source file.`}</p> : null}
    <ErrorBlock error={error} />
  </td></tr>
}
