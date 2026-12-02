import { t } from "@lingui/core/macro";
// Every label here is a function evaluated at render time: a module-level `t` is read once at import and keeps
// the first locale it saw (UX-B P2). Codes mirror the backend choices.

/** Reason-code wording for the uniform job flow (#141/#142). */
export const changeCodes = (): [string, string][] => [
  ["file_problem", t`Problem with the file`], ["wrong_format", t`Wrong file format`], ["too_large", t`Too large for the machine`],
  ["split_needed", t`Needs splitting into parts`], ["material_mismatch", t`Material does not suit the job`],
  ["missing_details", t`Missing details`], ["other", t`Something else`],
];

export const rejectCodes = (): [string, string][] => [
  ["not_allowed_content", t`Content not allowed here`], ["ip_concern", t`Copyright or IP concern`],
  ["not_eligible", t`Member not eligible`], ["for_someone_else", t`Made for someone else`],
  ["better_made_another_way", t`Better made another way`], ["too_large", t`Too large for the machine`], ["other", t`Something else`],
];

export const failCodes = (): [string, string][] => [
  ["adhesion", t`Bed adhesion`], ["nozzle_jam", t`Nozzle jam`], ["material_ran_out", t`Material ran out`],
  ["machine_fault", t`Machine fault`], ["power_cut", t`Power cut`], ["operator_error", t`Operator error`],
  ["file_problem", t`Problem with the file`], ["material_defect", t`Material defect`], ["other", t`Something else`],
];

export const fileGroups = (): [string, string][] => [
  ["fab-2d", t`2D cutting and engraving`], ["fab-3dprint", t`3D printing`], ["fab-cnc", t`CNC milling`],
  ["hardware-cad", t`Mechanical CAD`], ["hardware-pcb", t`Circuit boards`], ["embroidery", t`Embroidery`],
];

/** #142 OQ-6: the at-risk flag's wording per reason (the needed-by date never reorders the queue). */
export const atRiskLabels = (): Record<string, string> => ({
  needed_by_passed: t`Past its needed-by date`,
  eta_after_needed_by: t`At risk: finishes after its needed-by date`,
  needed_by_soon: t`At risk: needed by tomorrow, no estimate yet`,
});

/** Staff-facing explanation for a refused job action, keyed by the API error code. */
export const actionErrorHelp = (): Record<string, string> => ({
  quote_required: t`This machine type needs a quote the member approves first. Send a quote instead.`,
  job_too_long: t`This job is longer than this machine type allows. Tick “Accept anyway” to override.`,
  payment_due: t`This job’s charge must be paid before pickup. Settle it in Payments, then collect.`,
  machine_locked_out: t`This machine is locked out until its overdue maintenance is done.`,
  machine_booked: t`Someone else holds a booking on this machine right now. Choose another machine or wait.`,
});
