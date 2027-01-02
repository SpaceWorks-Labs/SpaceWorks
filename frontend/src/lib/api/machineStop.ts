/**
 * True for a request that only makes a machine or a pointer stop. Such a request is never asked about and never held
 * back, in no state of the space (decision 2328). The server has the same rule in `devices/stop_commands.py`.
 */
export function isMachineStop(path: string, body: unknown): boolean {
  if (path.endsWith("/shelf-pointer/clear")) return true;
  const indicate = path.endsWith("/indicate");
  if (!path.startsWith("/admin/adapter-bindings/") || (!indicate && !path.endsWith("/commands")) || typeof body !== "string") return false;
  try {
    const sent = JSON.parse(body) as { mode?: unknown; capability?: unknown; command?: unknown; params?: { on?: unknown; mode?: unknown } };
    if (indicate) return sent.mode === "clear";
    if (sent.capability === "locate.indicate") return sent.command === "indicate" && sent.params?.mode === "clear";
    if (sent.capability === "locate.calibrate") return sent.command === "clear";
    if (sent.capability === "job.dispatch") return sent.command === "cancel_job";
    return sent.capability === "control" && (sent.command === "pause" || sent.command === "cancel" || (sent.command === "power" && sent.params?.on === false));
  } catch { return false; }
}
