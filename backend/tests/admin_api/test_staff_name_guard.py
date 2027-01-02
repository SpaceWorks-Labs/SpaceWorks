"""Decision 2375: whoever returns the name of somebody who acted asks first whom the reader may know.

`staff_name_walk` finds every place that reads such a name. It must ask `makerspaces.colleague_names`, or stand below
under a true reason. A new place that does neither fails here. No database.
"""
from tests.admin_api.staff_name_walk import places, walk_apps

#: The name goes through the rule one step later or earlier than the place that reads it.
ASKED_BESIDE = """
admin_api/minor_consent_rows.py::_consent_row
admin_api/serializers_audit.py::AuditLogSerializer.get_actor_display
admin_api/views_archive_requests.py::MakerspaceArchiveRequestSerializer
bookings/serializers_organization_hours.py::OrganizationHoursLedgerRowSerializer.get_actor_name
card_designs/history.py::describe
devices/serializers_shelf.py::ShelfCheckSerializer.get_checked_by_name
machines/serializers_machines.py::MachineErrorLogSerializer
machines/serializers_machines.py::MachineUsageEntrySerializer
machines/serializers_workshop.py::SupervisedSessionSerializer.get_instructor_name
maintenance/incidents/serializers.py::IncidentSerializer.get_reporter_name
maintenance/repairs/serializers_issues.py::IssueEventSerializer.get_actor_name
operations/serializers_saved_views.py::SavedViewSerializer
payments/pricing/serializers_rules.py::LoanFeeWaiverSerializer.get_created_by_name
procurement/serializers.py::ToBuyItemSerializer
procurement/serializers.py::ToBuyReceiptSerializer
procurement/views_items_export.py::ToBuyExportView.get
"""

#: Only the platform's own staff read it, or it names the platform operator to the space on purpose.
PLATFORM = """
accounts/views_pii_access.py::_grant_row
accounts/views_platform_ip_access.py::IPAccessRuleSerializer.get_created_by
accounts/views_platform_native_apps.py::NativeAppSerializer
managed_hosting/serializers.py::HostingInvoiceReceiptSerializer.get_recorded_by
organizations/views_review.py::ReviewQueueRowSerializer.get_submitted_by
space_controls/views_announcements.py::PlatformAnnouncementSerializer.get_created_by
"""

#: The name of a member, an applicant or a public profile, not of who acted; or a person reads what concerns them.
MEMBER = """
admin_api/search.py::search_hits
admin_api/search_sources_more.py::extra_hits
admin_api/search_sources_r3.py::_volunteers
admin_api/serializers_member_memberships.py::MembershipRequestSerializer.get_user
event_reimbursements/staff_projection.py::claim_extras
event_reimbursements/staff_projection.py::request_extras
events/hackathons/admission_projection.py::project_owner
events/staged_forms/console.py::assignment_projector.project
hardware_requests/kiosk_online_commands.py::work_package
machines/views_supervised_people.py::SupervisedPeoplePickerView.get
makerspaces/account_profile_read.py::build_payload
makerspaces/account_profile_vouches.py::vouches_for
makerspaces/showcase_projects.py::_person
makerspaces/showcase_teammate_consent.py::notices
makerspaces/views_membership_invitations.py::_invitation_payload
"""

#: Whoever a follow-up is assigned to stays named (decision 2344), and these ask their own unit question.
OWN_RULE = """
analytics/services.py::_narrow_maker
events/hackathons/views_stages.py::project
maintenance/incidents/serializers.py::IncidentActionSerializer.get_assignee_name
makerspaces/lost_found_views.py::LostFoundStaffItemSerializer.get_claim_requested_by_name
makerspaces/lost_found_views.py::LostFoundStaffItemSerializer.get_claimed_by_label
operations/reports_audit.py::_audit_records
"""

#: The name is written into the actor's own record, never read back from another person's.
OWN_RECORD = """
events/services_registration_admission.py::create_pending_locked
hardware_requests/direct_loan_workflow.py::issue_direct_loan
machines/job_intake.py::submit_job
maintenance/repairs/views_member.py::MemberIssueListView.post
operations/report_export_jobs.py::_write_export
"""

TABLES = [set(table.split()) for table in (ASKED_BESIDE, PLATFORM, MEMBER, OWN_RULE, OWN_RECORD)]
EXEMPT = set().union(*TABLES)


def test_every_place_that_names_who_acted_asks_or_has_a_reason():
    unasked = {place for place, asks in walk_apps().items() if not asks}
    assert unasked - EXEMPT == set(), "ask makerspaces.colleague_names (on_page or staff_name), or give the true reason"
    assert EXEMPT - unasked == set(), "these rows name nothing any more: remove them"
    assert sum(map(len, TABLES)) == len(EXEMPT), "one reason per place"


def test_the_walk_finds_a_serializer_that_does_not_ask():
    source = '''
class LoanSerializer(ModelSerializer):
    approved_by_name = CharField(source="approved_by.username")

    def get_closed_by(self, row):
        user = row.closed_by
        return user.display_name if user else ""

    def get_checked_by(self, row):
        return staff_name(self.context, row.makerspace_id, ACTIONS, row.checked_by, row.checked_by.username)

    def get_member(self, row):
        return row.member.username

def owner_of(row):
    return _name(row.recorded_by)
'''
    assert places(source) == {"LoanSerializer": False, "LoanSerializer.get_closed_by": False,
                              "LoanSerializer.get_checked_by": True, "owner_of": False}
