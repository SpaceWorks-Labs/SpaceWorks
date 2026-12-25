"""Release-2 route classifications, second half (decisions 314(c), 341-343 and later).

Split out of `delegated_route_catalog_r2.py` when it crossed the 300-line ceiling; that module unions these
sets into its own, so every route keeps exactly the class it had there.
"""

MEMBERSHIP_ROUTES = set()
DELEGABLE_ROUTES = set()
PLATFORM_ONLY_ROUTES = set()

# Decision 314(c), the background-eraser adapter: provider settings are the Space Manager's own (manage_makerspace +
# `cards.photo_cutout`) or the superadmin's; cut-outs and the bulk photo upload re-check each card kind's own photo
# authority (member cards, staff cards, event organisers) and the same switch, so they are reachable like the
# single-photo routes.
MEMBERSHIP_ROUTES |= frozenset({"admin-image-adapter", "admin-image-adapter-test"})
PLATFORM_ONLY_ROUTES |= frozenset({"admin-platform-image-adapter", "admin-platform-image-adapter-test"})
DELEGABLE_ROUTES |= frozenset("""admin-member-card-photo-cutout admin-staff-card-photo-cutout
admin-event-id-card-photo-cutout admin-card-photo-batches admin-card-photo-batch admin-card-photo-batch-files
admin-card-photo-batch-item admin-card-photo-batch-apply admin-member-card-photo-review""".split())
# Decision 342: machine use logged with an event. The set/clear route re-checks MANAGE_MACHINES and machine
# scope; the event-side routes re-check event authority (event grants included).
MEMBERSHIP_ROUTES |= {"admin-machine-use-event", "admin-machine-use-event-options"}
DELEGABLE_ROUTES |= {"admin-event-machine-use", "admin-event-machine-use-cost"}
# Decisions 341/343: per-type consumable profiles, the type-template catalogue and a job's consumables. Each view
# re-checks its own authority (the per-type settings rule, the Space Manager for templates, the job's machine scope).
MEMBERSHIP_ROUTES |= frozenset("""machine-type-consumables machine-type-consumable-detail machine-type-consumable-stock
machine-type-templates machine-type-template-detail machine-type-template-apply admin-machine-job-consumables
machine-type-setup machine-type-booking-defaults-apply machine-type-documents machine-type-document-presign
machine-type-document-detail""".split())
# Decisions 978-982 (skills directory and projects gallery): staff moderation. Each view re-checks manage_members,
# the `membership.showcase` switch and member unit scope; none is delegable.
MEMBERSHIP_ROUTES |= frozenset("""admin-showcase-skills admin-showcase-projects admin-showcase-hides
admin-showcase-hide""".split())
MEMBERSHIP_ROUTES |= {"admin-presence-my-screen-privacy", "broadcast-history", "broadcast-recipient-preview"}
# COMP-5: the accounting journal CSV re-checks view_finance (moved here from delegated_route_catalog_r2.py at the ceiling).
MEMBERSHIP_ROUTES |= frozenset({"finance-accounting-export"})
# Decision 960 (groupings): dimensions, member values, staff grouping scope and smart groups. Each view re-checks its
# own action (view_member_units / manage_member_units / manage_members) and the `membership.groupings` /
# `membership.grouping_scoped_staff` switch; none is delegable.
MEMBERSHIP_ROUTES |= frozenset("""admin-grouping-dimensions admin-grouping-dimension admin-grouping-dimension-archive
admin-grouping-dimension-restore admin-grouping-value-create admin-grouping-value admin-grouping-value-archive
admin-grouping-value-restore admin-membership-groupings admin-staff-grouping-scope admin-smart-groups admin-smart-questions admin-smart-group
admin-smart-group-archive admin-smart-group-restore admin-smart-group-preview""".split())
# screens-04-r2 F2: the "Done by" search of the activity feed, over the reader's own scoped rows; not delegable.
MEMBERSHIP_ROUTES |= frozenset({"admin-activity-people"})
# Decision 980 (COMP-4): the notice board staff routes re-check manage_members and the `notifications.notice_board`
# switch; not delegable.
MEMBERSHIP_ROUTES |= frozenset({"admin-space-notices", "admin-space-notice", "admin-space-notice-image", "admin-membership-pause",
                                "admin-membership-pauses", "admin-lost-found", "admin-lost-found-item",
                                "admin-lost-found-claim", "admin-lost-found-claim-decline", "admin-lost-found-dispose"})
# Decision 975 (JOIN-B2): test (quiz) staff routes re-check manage_members, the unit scope on people and the
# `membership.quizzes` switch; not delegable.
MEMBERSHIP_ROUTES |= frozenset("""admin-quizzes admin-quiz-preview admin-quiz admin-quiz-archive admin-quiz-versions
admin-quiz-version-diff admin-quiz-results admin-quiz-attempts admin-quiz-attempt admin-quiz-attempt-grade""".split())
# Parity O-B2: bulk register actions and "ask for changes" re-check manage_members (+ manage_member_cards for the
# card actions), the unit scope and their own `membership.*` switch; neither is delegable.
MEMBERSHIP_ROUTES |= frozenset({"admin-member-register-bulk", "admin-membership-request-changes"})
# Decision 975: hold / resume a join request re-check manage_members, the unit scope and (hold) its own switch.
MEMBERSHIP_ROUTES |= frozenset({"admin-membership-request-hold", "admin-membership-request-unhold"})
# Decision 2329: the sensitive answers of one registration, booking or application re-check view_finance, the unit scope and the personal-data
# window, and audit each look; not delegable.
MEMBERSHIP_ROUTES |= {"admin-event-registration-private-answers", "admin-booking-private-answers",
                      "admin-membership-request-private-answers"}
# The setup wizard's areas (persona-fx-setup F1) re-check manage_makerspace and, to write, the unit limit; not delegable.
MEMBERSHIP_ROUTES |= {"admin-makerspace-setup-areas"}
# Decision 2125: a person's data export or erasure request entered by staff re-checks manage_members and the unit scope;
# not delegable.
MEMBERSHIP_ROUTES |= frozenset({"admin-member-data-export", "admin-member-data-export-download",
                                "admin-member-erasure-record"})
