import { unreadableDate } from '../../../lib/format';
import { newCriterion } from './RubricEditor';
import type { RoundSettings } from './RoundSettingsFields';
import type { Criterion, Prize, Round, Track } from './types';

export type DefinitionKind = 'tracks' | 'prizes' | 'judging-rounds';
export type RoundRow = Round & { submission_stage_id?: number | null; share_feedback?: boolean; judge_reminders?: boolean };
/** Everything the form can hold. One object, so a new record starts blank instead of with the last one's settings. */
export type DefinitionDraft = { name: string; description: string; capacity: number; track: string; sponsor: string; count: number;
  sponsorProposal: boolean; amount: string; mode: string; normalization: string; criteria: Criterion[]; views: number;
  opensAt: string | null; closesAt: string | null; minutesPerView: number; judgingMinutes: number; guidance: string; exploration: string;
  settings: RoundSettings; stageId: string; roundState: string };

export const blankDraft = (): DefinitionDraft => ({ name: '', description: '', capacity: 0, track: '', sponsor: '', count: 1, sponsorProposal: false,
  amount: '', mode: 'weighted_1_5', normalization: 'none', criteria: [newCriterion([])], views: 3, opensAt: null, closesAt: null, minutesPerView: 4,
  judgingMinutes: 45, guidance: '', exploration: '0.10', settings: { visibility: 'assigned', fresh_eyes: false, panel: [] }, stageId: '', roundState: 'draft' });

/** Times travel to the minute, as the form shows them. */
const minute = (iso: string | null | undefined) => !iso ? null : unreadableDate(iso) ? iso : new Date(iso).toISOString().slice(0, 16) + ':00Z';

export function draftOf(row: Track | Prize | Round): DefinitionDraft {
  const draft = blankDraft();
  if ('mode' in row) { const round = row as RoundRow; return { ...draft, name: round.key, mode: round.mode, views: round.min_reviews, normalization: round.normalization,
    criteria: round.criteria, opensAt: minute(round.opens_at), closesAt: minute(round.closes_at), minutesPerView: round.minutes_per_view,
    judgingMinutes: round.judging_minutes, guidance: round.guidance ?? '', exploration: (round.exploration ?? 0.1).toFixed(2),
    settings: { visibility: round.visibility === 'all' ? 'all' : 'assigned', fresh_eyes: Boolean(round.fresh_eyes), panel: round.panel ?? [],
      share_feedback: Boolean(round.share_feedback), judge_reminders: Boolean(round.judge_reminders) },
    stageId: String(round.submission_stage_id ?? ''), roundState: round.state ?? 'draft' }; }
  if ('award_count' in row) return { ...draft, name: row.name, description: row.description, count: row.award_count, track: String(row.track_id ?? ''),
    sponsor: String(row.sponsor_id ?? ''), sponsorProposal: row.winner_selection_mode === 'sponsor_proposal', amount: row.amount_per_winner ?? '' };
  return { ...draft, name: row.name, description: row.description, capacity: row.capacity };
}

/** The request body of the draft on screen. */
export function draftFields(kind: DefinitionKind, draft: DefinitionDraft): Record<string, unknown> {
  if (kind === 'judging-rounds') { const { settings, mode } = draft; return { key: draft.name, mode, min_reviews: draft.views,
    normalization: mode === 'weighted_1_5' ? draft.normalization : 'none', opens_at: minute(draft.opensAt), closes_at: minute(draft.closesAt),
    minutes_per_view: draft.minutesPerView, judging_minutes: draft.judgingMinutes, visibility: settings.visibility, fresh_eyes: settings.fresh_eyes,
    panel: settings.panel, share_feedback: Boolean(settings.share_feedback), judge_reminders: Boolean(settings.judge_reminders),
    submission_stage_id: draft.stageId ? Number(draft.stageId) : null, ...(mode === 'weighted_1_5' ? { criteria: draft.criteria } : {}),
    ...(mode === 'pairwise' ? { guidance: draft.guidance, exploration: draft.exploration } : {}) }; }
  return { name: draft.name, description: draft.description, ...(kind === 'tracks' ? { capacity: draft.capacity } : {
    amount_per_winner: draft.amount.trim() || null, award_count: draft.count, track_id: draft.track ? Number(draft.track) : null,
    sponsor_id: draft.sponsor ? Number(draft.sponsor) : null, winner_selection_mode: draft.sponsorProposal ? 'sponsor_proposal' : 'manager' }) };
}

export function editableDefinition(row: Track | Prize | Round): Record<string, unknown> {
  if ('mode' in row) return { key: row.key, mode: row.mode, min_reviews: row.min_reviews, normalization: row.normalization,
    opens_at: minute(row.opens_at), closes_at: minute(row.closes_at),
    minutes_per_view: row.minutes_per_view, judging_minutes: row.judging_minutes,
    visibility: row.visibility ?? 'assigned', fresh_eyes: Boolean(row.fresh_eyes), panel: row.panel ?? [],
    submission_stage_id: (row as RoundRow).submission_stage_id ?? null,
    share_feedback: Boolean((row as RoundRow).share_feedback),
    judge_reminders: Boolean((row as RoundRow).judge_reminders),
    ...(row.mode === 'weighted_1_5' ? { criteria: row.criteria } : {}),
    ...(row.mode === 'pairwise' ? { guidance: row.guidance ?? '', exploration: (row.exploration ?? 0.1).toFixed(2) } : {}) };
  return { name: row.name, description: row.description, ...('award_count' in row ? {
    award_count: row.award_count, track_id: row.track_id, sponsor_id: row.sponsor_id, winner_selection_mode: row.winner_selection_mode,
    amount_per_winner: row.amount_per_winner ?? null,
  } : { capacity: row.capacity }) };
}

/** A PATCH contains the local changes only; server-owned/read-only fields never travel. */
export function changedFields(original: Record<string, unknown>, draft: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(draft).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(original[key])));
}
