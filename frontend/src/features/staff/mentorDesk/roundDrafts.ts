/** A mentor's visits use the shared on-device drafts; judges' scores do too. */
export {
  clearDeviceDraft as clearTeamDraft, clearDeviceDrafts as clearRoundDrafts, readDeviceDraft as readRoundDraft, saveDeviceDraft as saveRoundDraft,
} from '../../../lib/deviceDrafts'
