import type { AreaRegistry } from "./types";

/** UI-EDIT-A edit flows for presence (decisions 1121-1123). A pending entry is a known gap; map its states and lower the ceiling. */
export const registry: AreaRegistry = {
  area: "presence",
  owner: "UI-EDIT-A",
  owns: [
    "features/presence/",
    "features/spaceDisplay/StaffScreenPrivacy.tsx",
  ],
  pendingCeiling: 0,
  flows: {
    "features/spaceDisplay/StaffScreenPrivacy.tsx": {
      flow: "Save the current staff member's display privacy in the selected space",
      states: { "privacy changed": ["features/spaceDisplay/StaffScreenPrivacy.test.tsx > updates the signed-in staff member’s display privacy in the selected space"] },
    },
    "features/presence/PresencePrivacySettings.tsx": {
      "flow": "Presence display privacy switches",
      "states": {
        "names shown": [
          "features/presence/PresenceStaff.test.tsx > saves show-names and the personal opt-out switch"
        ],
        "names hidden for everyone": [
          "features/presence/PresenceStaff.test.tsx > disables the opt-out switch while names are hidden for everyone"
        ]
      }
    },
    "features/presence/PresenceRoster.tsx": {
      "flow": "Check a present person out from the staff roster",
      "states": {
        "checked in": [
          "features/presence/PresenceRoster.states.test.tsx > asks before checking someone out, says their visit ends, and sends nothing on Cancel",
          "features/presence/PresenceRoster.states.test.tsx > closes the confirm once the check-out succeeds"
        ],
        "nobody present": [
          "features/presence/PresenceRoster.states.test.tsx > shows the empty state, and plural-correct zero count, when nobody is checked in"
        ],
        "role: no presence permission": [
          "features/presence/PresenceRoster.states.test.tsx > announces a permission refusal on check-out as an alert and keeps the person listed"
        ],
        "server failure": [
          "features/presence/PresenceRoster.states.test.tsx > keeps the person listed and shows an alert when check-out fails"
        ]
      }
    },
    "features/presence/StaffCheckInDialog.tsx": {
      "flow": "Check a member or guest in on staff authority",
      "states": {
        "member, not present": [
          "features/presence/PresenceStaff.test.tsx > checks a member in on staff authority, without any location"
        ],
        "guest, no waiver": [
          "features/presence/StaffCheckInDialog.guests.test.tsx > finds a guest-pass holder and stamps the waiver while checking them in"
        ],
        "guest, waiver on file": [
          "features/presence/StaffCheckInDialog.guests.test.tsx > shows a waiver already on file and asks for no desk stamp"
        ],
        "guest search refused": [
          "features/presence/StaffCheckInDialog.guests.test.tsx > keeps working as a member search when the guest search is refused, and explains a missing waiver"
        ]
      }
    },
    "features/presence/api.ts": {
      "flow": "Presence mutations: member check-in, renew and check-out; staff check-in/out and privacy",
      "states": {
        "check in": [
          "features/presence/api.states.test.tsx > a member check-in writes the live session into the cache without refetching"
        ],
        "renew / refused": [
          "features/presence/api.states.test.tsx > renewing keeps the member active and a refused renewal leaves the cache untouched"
        ],
        "check out": [
          "features/presence/api.states.test.tsx > checking out clears the session and the renewable offer"
        ],
        "staff check-in / check-out": [
          "features/presence/api.states.test.tsx > staff check-in and check-out go to the makerspace's scoped routes, with the guest waiver stamp only when asked"
        ],
        "privacy": [
          "features/presence/api.states.test.tsx > saving the privacy switches sends only the changed field"
        ]
      }
    },
  },
};
