import { t } from "@lingui/core/macro";

export type ReprintFault = "" | "space" | "member";
export type ReprintSubject = { status?: string; prepay?: boolean; fail_fault?: string; reprint_covered?: boolean };

/** Decision 2232: a paid job is not charged twice for one result unless the member caused the failure. */
export function reprintNote(job: ReprintSubject | undefined, fault: ReprintFault = "") {
  const cause = job?.fail_fault || fault;
  const failed = job?.status === "failed";
  if (failed && job.prepay && cause !== "member" && job.reprint_covered !== false) {
    return t({ id: "machines.reprint.paid", message: "No new charge. The original payment covers this reprint." });
  }
  if (failed && cause === "space") {
    return t({ id: "machines.reprint.spaceFault", message: "The failed run is not charged. This reprint is charged once, when it completes, if the space charges for machine jobs." });
  }
  return t({ id: "machines.reprint.charged", message: "This reprint is new work: it is charged when it completes, if the space charges for machine jobs." });
}
