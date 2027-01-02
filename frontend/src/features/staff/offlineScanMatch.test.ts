import { describe, expect, it } from "vitest";

import type { OfflineRoster, OfflineRosterRegistration } from "./eventCheckInOfflineApi";
import { findScanned } from "./offlineScanMatch";

const FAR = "7f1d2c3b-4a59-4687-9a0b-c1d2e3f4a5b6";
/** The same value is in backend/tests/events/test_unit_scope_wider_1b_roster.py. */
const FAR_PRINT = "0377d26bfaae37493705b6fc9945347ea057e1d5e5844213d62b26897d670940";
const V2_PRINT = "7f3aa8d0c5cea317d9fca585cb8cfa84aa4fe57866e0cb64d7d4034a7b3d43c1";
const row = (registration_id: number, checkin_token: string | null, checkin_fingerprint?: string) =>
  ({ registration_id, checkin_token, checkin_fingerprint, name: "", host_waiver_state: "on_file" });
const roster = (registrations: ReturnType<typeof row>[], code_salt?: string) => ({ registrations, code_salt }) as unknown as OfflineRoster;

describe("finding the scanned person in the offline roster (decision 2330)", () => {
  const limited = roster([row(1, "NEAR-CODE"), row(2, "", FAR_PRINT), row(3, "", V2_PRINT), row(4, null)], "salt");

  it("matches a guest of another unit by fingerprint and hands back the scanned code", async () => {
    expect(await findScanned(limited, ` ${FAR.toUpperCase()} `)).toMatchObject({ registration_id: 2, checkin_token: FAR.toUpperCase() });
    expect(await findScanned(limited, "SWEC2.AbCdEf")).toMatchObject({ registration_id: 3, checkin_token: "SWEC2.AbCdEf" });
  });

  it("refuses a SWEC2 code in the wrong case, as the sync does; a UUID in capitals still matches (wider-1-r3 F3)", async () => {
    for (const wrong of ["swec2.aBcDeF", "SWEC2.ABCDEF", "swec2.AbCdEf"]) {
      expect(await findScanned(limited, wrong)).toBeUndefined();
      expect(await findScanned(roster([row(5, "SWEC2.AbCdEf")]), wrong)).toBeUndefined();
    }
    expect(await findScanned(roster([row(5, "SWEC2.AbCdEf")]), "SWEC2.AbCdEf")).toMatchObject({ registration_id: 5 });
    expect(await findScanned(roster([row(9, FAR)]), FAR.toUpperCase())).toMatchObject({ registration_id: 9 });
  });

  it("still matches plain codes, also in a roster downloaded before", async () => {
    expect(await findScanned(limited, "near-code")).toMatchObject({ registration_id: 1, checkin_token: "NEAR-CODE" });
    expect(await findScanned(roster([row(9, FAR)]), FAR)).toMatchObject({ registration_id: 9 });
  });

  it("passes over a guest without a code, as the server really sends one (api-contract-r5 L1)", async () => {
    const without: OfflineRosterRegistration = { registration_id: 8, checkin_token: null, name: "No code", host_waiver_state: "on_file" };
    const list = { ...roster([row(1, "NEAR-CODE")]), registrations: [without, { ...without, registration_id: 1, checkin_token: "NEAR-CODE" }] };
    expect(await findScanned(list, "near-code")).toMatchObject({ registration_id: 1 });
    expect(await findScanned(list, "null")).toBeUndefined();
  });

  it("matches nobody for an empty scan, a fingerprint typed in, or another salt", async () => {
    expect(await findScanned(limited, "  ")).toBeUndefined();
    expect(await findScanned(limited, FAR_PRINT)).toBeUndefined();
    expect(await findScanned({ ...limited, code_salt: "other" }, FAR)).toBeUndefined();
  });
});
