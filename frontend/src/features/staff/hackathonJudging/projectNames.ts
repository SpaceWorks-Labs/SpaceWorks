import { t } from "@lingui/core/macro";
import type { Round } from './types';

export type ProjectNames = ReadonlyMap<number, string>;

/** Titles of every project the loaded rounds judge. The server names a row under the same permission as the row itself. */
export const projectNames = (rounds: readonly Pick<Round, 'rows'>[]): ProjectNames =>
  new Map(rounds.flatMap(round => round.rows.flatMap(row => row.title ? [[row.snapshot_id, row.title] as const] : [])));

/** The number stays only as a fallback, for a project no loaded round names (withdrawn, or an untitled one). */
export const projectName = (names: ProjectNames, id: number) => names.get(id) || t`Project ${id}`;
