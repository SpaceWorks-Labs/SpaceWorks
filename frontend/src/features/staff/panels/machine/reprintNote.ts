import { t } from "@lingui/core/macro";

/** Decision 2193: only a re-run after the space's own fault is covered by the original payment. */
export function reprintNote(job: { status?: string; prepay?: boolean; fail_fault?: string } | undefined) {
  if (job?.status === "failed" && job.fail_fault === "space") {
    return job.prepay
      ? t({ id: "machines.reprint.covered", message: "No new charge. The space was at fault, so the original payment covers this reprint." })
      : t({ id: "machines.reprint.spaceFault", message: "The failed run is not charged. This reprint is charged once, when it completes, if the space charges for machine jobs." });
  }
  return t({ id: "machines.reprint.charged", message: "This reprint is new work: it is charged when it completes, if the space charges for machine jobs." });
}
