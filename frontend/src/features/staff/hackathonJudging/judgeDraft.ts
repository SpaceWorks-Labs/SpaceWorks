import { useEffect, useRef, useState } from 'react';
import { clearDeviceDraft, heldDraft, holdDraft, readDeviceDraft } from '../../../lib/deviceDrafts';
import { useClosingTime } from '../../../lib/useClosingTime';
import type { Assignment, Scope } from './types';

export type JudgeInput = { scores: Record<string, number>; notes: string; feedback: string; ranked: string[]; reason: string };
/** What a judge typed on one card, and the saved version it was typed on. */
type JudgeDraft = { version: number; start: JudgeInput; input: JudgeInput };
/** A round without a closing time keeps its drafts this long. */
const OPEN_ENDED_MS = 30 * 86_400_000;

const inputOf = (row: Assignment): JudgeInput => ({ scores: row.scores, notes: row.notes,
  feedback: row.team_feedback ?? '', ranked: ['', '', ''], reason: '' });
const text = (input: JudgeInput) => JSON.stringify([Object.entries(input.scores).sort(), input.notes, input.feedback, input.ranked, input.reason.trim()]);
export const draftPlace = (scope: Scope, roundId: number) =>
  `judge:${scope.context}:${scope.actorId}:${scope.makerspaceId}:${scope.eventId}:${roundId}`;

/** The fields of one judging card. What is typed stays on this device until it is sent; `place` empty keeps nothing. */
export function useJudgeDraft(row: Assignment, place = '') {
  const [draft, setDraft] = useState<JudgeDraft | null>(() => place ? heldDraft<JudgeDraft>(place, row.id) : null);
  const [restored, setRestored] = useState(draft !== null); const [unkept, setUnkept] = useState(false);
  const touched = useRef(draft !== null);
  const { id } = row; const closesAt = row.closes_at ?? undefined; const open = row.allowed_actions.length > 0;
  useEffect(() => {
    if (!place || touched.current) return;
    let live = true;
    readDeviceDraft<JudgeDraft>(place, id, closesAt).then(found => {
      if (!live || !found || touched.current) return;
      touched.current = true; setDraft(found); setRestored(true);
    }).catch(() => undefined);
    return () => { live = false; };
  }, [place, id, closesAt]);
  const drop = () => { if (place) void clearDeviceDraft(place, id).catch(() => undefined); };
  // Nothing can be sent any more: the text stays on screen, but not on the device.
  useEffect(() => { if (!open && place) void clearDeviceDraft(place, id).catch(() => undefined); }, [open, place, id]);
  useClosingTime(closesAt, Boolean(place), drop);
  const typed = draft !== null && text(draft.input) !== text(draft.start);
  // Once our own save has come back with the list, the saved row speaks for itself again.
  const current = draft && (typed || row.version < draft.version) ? draft : null;
  const input = current?.input ?? inputOf(row);
  // What is sent names the version it was typed on, so scores given elsewhere since are never overwritten unseen.
  const version = current?.version ?? row.version;
  const change = (part: Partial<JudgeInput>) => {
    touched.current = true;
    const next = { version, start: current?.start ?? inputOf(row), input: { ...input, ...part } };
    setDraft(next);
    if (!place) return;
    if (text(next.input) === text(next.start)) drop();
    else holdDraft(place, id, closesAt ?? new Date(Date.now() + OPEN_ENDED_MS).toISOString(), next, ok => setUnkept(!ok && !(closesAt && Date.parse(closesAt) <= Date.now())));
  };
  /** The server has it: `version` is the one it answered with. */
  const sent = (version: number | undefined) => {
    setDraft(version ? { version, start: input, input } : null); setRestored(false); drop();
  };
  const discard = () => { setDraft(null); setRestored(false); drop(); };
  return { input, change, typed, version, outdated: typed && row.version > version, restored: restored && typed, unkept: unkept && typed, waiting: current !== null && !typed, sent, discard, drop };
}
