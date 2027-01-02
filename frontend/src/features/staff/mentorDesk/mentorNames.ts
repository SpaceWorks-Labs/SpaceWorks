import { ph, t } from "@lingui/core/macro";

/** The server withholds a name the viewer may not see, so every title still has words. */
export const mentorTitle = (row: { mentor_assignment_id: number; mentor_name?: string }) =>
  row.mentor_name || t`Mentor ${ph({ mentorAssignmentId: row.mentor_assignment_id })}`
export const teamTitle = (row: { team_id: number; team_name?: string }) => row.team_name || t`Team ${ph({ teamId: row.team_id })}`
