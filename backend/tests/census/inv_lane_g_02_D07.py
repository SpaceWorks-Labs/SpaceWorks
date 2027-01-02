"""D07 inventory lane G, second half: report export jobs, member routes, the stock watch and space-move reads.

Importing this module never touches the database. Its cases are test_inv_lane_g_02_D07 (report exports) and
test_inv_lane_g_04_D07 (everything else); they run every time, so the claims need no recorder.

    SLOT_PAIRS      (operation key, selector): a real other object and a missing one are sent, the home call goes through.
    OPERATION_KEYS  operations those files call.
"""
SPACE = "/api/v1/admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export"
PLATFORM = "/api/v1/admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export"
AGGREGATE = "/api/v1/admin/reports/<slug:report_key>/export"
MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>"
MOVES = "/api/v1/admin/platform/tenant-migrations"
WATCH = "public/<slug:makerspace_slug>/inventory/<int:pk>/watch/"

# name suffix, path suffix, verbs, selectors
JOBS = (
    ("job", "/jobs", ("GET", "POST"), ("report_key",)),
    ("job-detail", "/jobs/<uuid:job_id>", ("GET",), ("report_key", "job_id")),
    ("job-download", "/jobs/<uuid:job_id>/download", ("GET", "POST"), ("report_key", "job_id")),
    ("job-ticket", "/jobs/<uuid:job_id>/download-ticket", ("POST",), ("report_key", "job_id")),
)


def _reports():
    for kind, path, verbs, selectors in JOBS:
        platform = "platform-tenant-report-" + {"job-download": "download", "job-ticket": "ticket"}.get(kind, kind)
        for name, base in (("report-export-" + kind, SPACE), (platform, PLATFORM),
                           ("report-export-" + kind + "-aggregate", AGGREGATE)):
            for verb in verbs:
                yield (name, verb, base + path), selectors
    for name, base in (("report-export-estimate", SPACE), ("platform-tenant-report-estimate", PLATFORM),
                       ("report-export-estimate-aggregate", AGGREGATE)):
        yield (name, "GET", base + "/estimate"), ("report_key",)


def _others():
    projects = "/api/v1/member/projects/<int:pk>/invitations"
    sponsored = MEMBER + "/guest-passes/sponsored/invitations"
    yield ("member-project-pending-invite", "DELETE", projects + "/<int:invite_id>"), ("pk", "invite_id")
    yield ("member-project-pending-invites", "GET", projects), ("pk",)
    yield ("member-sponsored-invites", "GET", sponsored), ("makerspace_id",)
    yield ("member-sponsored-invite-withdraw", "POST", sponsored + "/withdraw"), ("makerspace_id",)
    yield ("member-ticket-transfer", "DELETE", MEMBER + "/event-registrations/<int:pk>/transfer/"), ("makerspace_id", "pk")
    yield ("member-verification", "GET", MEMBER + "/verification"), ("makerspace_id",)
    for verb in ("GET", "POST", "DELETE"):
        yield ("public-inventory-watch", verb, "/api/" + WATCH), ("makerspace_slug", "pk")
    yield ("v1:public-inventory-watch", "GET", "/api/v1/" + WATCH), ("makerspace_slug", "pk")
    yield ("public-hosting-request-resend-confirmation", "POST", "/api/v1/public/hosting/requests/resend-confirmation"), ()
    yield ("tenant-migration-moves", "GET", MOVES + "/moves"), ()
    yield ("tenant-migration-move-receipt", "GET", MOVES + "/moves/<int:move_id>/receipt"), ("move_id",)
    yield ("tenant-migration-target-receipt", "GET",
           MOVES + "/imports/<uuid:job_id>/pairings/<uuid:pairing_id>/receipt"), ("job_id", "pairing_id")
    yield ("tenant-migration-source-force-reopen", "POST",
           "/api/v1/admin/makerspace/<int:makerspace_id>/tenant-migration/pairings/<uuid:pairing_id>/force-reopen"), ("pairing_id",)


CASES = tuple(_reports()) + tuple(_others())
SLOT_PAIRS = {(key, selector) for key, selectors in CASES for selector in selectors}
OPERATION_KEYS = {key for key, _selectors in CASES}
