import type { OfflineRoster, ScannedGuest } from "./eventCheckInOfflineApi";

/** As the sync reads a code: a UUID in any case, a `SWEC2.` code only exactly as issued (unit-scope-wider-1-r3 F3). */
const asTheSyncReadsIt = (code: string) => code.toLowerCase().startsWith("swec2.") ? code : code.toLowerCase();

/** The server's `events/checkin_fingerprint.py`: hex sha256 of `salt:code`. */
async function fingerprint(salt: string, code: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${salt}:${code}`));
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * The person whose code was scanned, found without the network (decision 2330). A roster of staff limited to one unit
 * holds only a fingerprint for guests of other units; their row comes back with the code that was really scanned, so the
 * check-in is queued and synchronized with it. Rosters downloaded before that hold every code and match as before.
 */
export async function findScanned(roster: OfflineRoster, scanned: string): Promise<ScannedGuest | undefined> {
  const code = scanned.trim();
  if (!code) return undefined;
  const comparable = asTheSyncReadsIt(code);
  const plain = roster.registrations.find((row): row is ScannedGuest =>
    Boolean(row.checkin_token) && asTheSyncReadsIt(row.checkin_token!) === comparable);
  if (plain || !roster.code_salt) return plain;
  const wanted = await fingerprint(roster.code_salt, comparable);
  const hidden = roster.registrations.find(row => row.checkin_fingerprint === wanted);
  return hidden && { ...hidden, checkin_token: code };
}
