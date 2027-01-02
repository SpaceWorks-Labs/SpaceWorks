import { t } from "@lingui/core/macro";
import { useState } from 'react';
import { ErrorBlock } from '../../../components/ui';
import { useGalleryConsent, type MemberScope } from './api';
import { PrivateProgrammeBoundary } from './PrivateProgrammeBoundary';
import { isAccessLoss } from './accessLoss';
import { LogoLoader } from '../../../components/LogoLoader';
import { isRetryable } from "../../../lib/api/errors";
import { linkKindLabel } from "../hackathonSubmissions/kindLabels";

function GalleryPrivacyForm({ scope, teamId, snapshotId, leader, items = [] }: {
  scope: MemberScope; teamId: number; snapshotId: number; leader: boolean;
  items?: { id: number; kind: 'asset' | 'link'; label: string }[];
}) {
  const { query, mutate } = useGalleryConsent(scope, teamId, snapshotId);
  const [selection, setSelection] = useState<{ version: number; keys: string[]; metadata: boolean }>();
  const [withdraw, setWithdraw] = useState<string[]>([]);
  const [consent, setConsent] = useState(false); const [message, setMessage] = useState('');
  const version = query.data?.version ?? 0;
  const publicKeys = [...(query.data?.asset_ids ?? []).map(id => `asset:${id}`), ...(query.data?.link_ids ?? []).map(id => `link:${id}`)];
  const catalogue = query.data?.items?.map(item => ({ ...item, label: item.kind === 'link' ? linkKindLabel(item.label) : item.label }))
    ?? items.map(item => ({ ...item, selectable: true }));
  const selectableKeys = new Set(catalogue.filter(item => item.selectable).map(item => `${item.kind}:${item.id}`));
  const current = selection?.version === version ? selection
    : { version, keys: query.data?.items ? publicKeys.filter(key => selectableKeys.has(key)) : publicKeys,
      metadata: query.data?.metadata_public ?? false };
  const activeWithdraw = withdraw.filter(key => publicKeys.includes(key));
  const ids = (keys: string[], kind: string) => keys.filter(key => key.startsWith(`${kind}:`)).map(key => Number(key.split(':')[1]));
  const removed = publicKeys.filter(key => !current.keys.includes(key));
  const run = (action: 'grant' | 'withdraw', all = false) => {
    setMessage('');
    mutate.mutate({
      suffix: `teams/${teamId}/gallery-consent/${action}/`, version,
      fields: action === 'grant' ? { snapshot_id: snapshotId, metadata_public: current.metadata,
        asset_ids: ids(current.keys, 'asset'), link_ids: ids(current.keys, 'link'), consent }
        : all ? { scope: 'all' } : { scope: 'items', asset_ids: ids(activeWithdraw, 'asset'), link_ids: ids(activeWithdraw, 'link') },
    }, { onSuccess: () => {
      setMessage(action === 'withdraw' ? t`Your privacy change is effective now.` : t`Consent saved. Publishing still requires an organizer action.`);
      setSelection(undefined); setWithdraw([]); setConsent(false);
    } });
  };
  if (isAccessLoss(mutate.error)) return <ErrorBlock error={mutate.error} />;
  if (query.isError) return <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  return <section className="grid gap-4" aria-label={t`Team gallery privacy`}>
    <h2 className="title-section">{t`Your team’s public project`}</h2>
    <p className="text-sm text-muted">{t`Any active member of the frozen team can make the project or individual items private immediately. Publishing requires the team leader’s explicit choice and an organizer’s selection.`}</p>
    {query.isLoading ? <LogoLoader label={t`Loading project privacy…`} size={48} className="min-h-16 py-3" /> : <p className="text-sm">{query.data?.metadata_public ? t`Metadata is approved for publication` : t`Metadata is private`}{query.data?.publication_state ? ` · ${publicationStateLabel(query.data.publication_state)}` : ''}</p>}
    {publicKeys.length ? <fieldset className="grid gap-2" disabled={mutate.isPending || query.isLoading}>
      <legend className="mb-2 text-sm font-semibold">{t`Choose items to make private`}</legend>
      {catalogue.filter(item => publicKeys.includes(`${item.kind}:${item.id}`)).map(item => {
        const key = `${item.kind}:${item.id}`;
        return <label key={key} className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={activeWithdraw.includes(key)}
          onChange={e => setWithdraw(e.target.checked ? [...activeWithdraw, key] : activeWithdraw.filter(value => value !== key))} />{item.label}</label>;
      })}
    </fieldset> : null}
    <div className="flex flex-wrap gap-2"><button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !activeWithdraw.length || !version} onClick={() => run('withdraw')}>{t`Make chosen items private`}</button>
      <button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !query.data?.version} onClick={() => run('withdraw', true)}>{t`Make the whole project private`}</button></div>
    {leader ? <fieldset className="grid gap-3 border-t border-line pt-4" disabled={mutate.isPending || query.isLoading}>
      <legend className="mb-2 font-semibold">{t`Leader’s publication choice`}</legend>
      <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={current.metadata} onChange={e => setSelection({ ...current, metadata: e.target.checked })} />{t`Allow public project title and description`}</label>
      {catalogue.filter(item => item.selectable).map(item => {
        const key = `${item.kind}:${item.id}`;
        return <label key={key} className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={current.keys.includes(key)}
          onChange={e => setSelection({ ...current, keys: e.target.checked ? [...current.keys, key] : current.keys.filter(value => value !== key) })} />
          <span>{item.label} <span className="text-sm text-muted">{publicKeys.includes(key) ? t`Approved for publication` : t`Private`}</span></span></label>;
      })}
      <p role="status" className={removed.length ? "text-sm text-warn-ink" : "sr-only"}>{removed.length ? t`Saving will make the unchecked items private.` : ""}</p>
      <label className="flex min-h-11 items-start gap-3"><input className="mt-1" type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />{t`I approve this frozen project and only the chosen files and links for public publication.`}</label>
      <button type="button" className="desk-button-primary min-h-11" disabled={!current.metadata || !consent} onClick={() => run('grant')}>{t`Save public selection`}</button>
      <p className="text-sm text-muted">{t`Regranting consent does not restore an old public URL. The organizer must publish an explicit amendment.`}</p>
    </fieldset> : null}
    <ErrorBlock error={mutate.error} /><p role="status" className="text-sm text-muted">{message}</p>
  </section>;
}

const publicationStateLabel = (state: string) => ({ published: t`Published`, unpublished: t`Not published`,
  amendment_required: t`Changes needed before publishing` } as Record<string, string>)[state] ?? t`Status unknown`;

export function GalleryPrivacy(props: Parameters<typeof GalleryPrivacyForm>[0]) {
  return <PrivateProgrammeBoundary identity={`${props.scope.actorId}:${props.scope.makerspaceId}:${props.scope.eventId}:${props.teamId}:${props.snapshotId}`}><GalleryPrivacyForm {...props} /></PrivateProgrammeBoundary>;
}
