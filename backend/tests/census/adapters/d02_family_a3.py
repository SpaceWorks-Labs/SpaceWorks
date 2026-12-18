"""D02 family lane A2 (2/2): body facts for the member-events routes seeded in ``d02_family_a2``.

``VALUES`` callables return facts the sampler cannot know (a real profile selection, an upload's filename and
format, the generation and version of the asset the hook made, a payee template the space enables, the winning
team's member). The caller keeps only the serializer's declared fields and these win over the default facts.
"""
from decimal import Decimal

from tests.census.adapters.d02_family_a2 import AWARD, MEMBER, PPTX, TEAM, claim_body


def _fresh(world, key):
    row = world.objects[key]
    row.refresh_from_db()
    return row


def _presentation(world, operation, serializer, bindings):
    from apps.events.profile_photos.models import EventMemberPresentation
    row = EventMemberPresentation.objects.filter(event=world.objects["event"], member=world.actor).first()
    # No photo source selected: the plain "choose nothing" selection every registered member may save.
    return {"expected_version": row.version if row else 0, "profile_id": None, "membership_id": None,
            "source_revision": None, "print_photo_consent": False, "public_card_consent": False,
            "public_card_scopes": []}


def _upload(world, operation, serializer, bindings, *, create, body):
    if operation.path.endswith("from-saved/"):
        return {}
    if operation.path.endswith(create):
        return body
    if "asset" not in world.objects:
        return {}
    asset = _fresh(world, "asset")
    return {"expected_version": asset.version, "generation": asset.generation, "part_numbers": [1]}


def _resumes(world, operation, serializer, bindings):
    return _upload(world, operation, serializer, bindings, create="participant-resumes/",
                   body={"filename": "d02-resume.pdf", "bytes": 128, "mime": "application/pdf"})


def _team_assets(world, operation, serializer, bindings):
    return _upload(world, operation, serializer, bindings, create="/assets/", body={
        "filename": "d02-slides.pptx", "mime": PPTX, "bytes": 128, "group": "deck"})


def _gallery_grant(world, operation, serializer, bindings):
    project = _fresh(world, "submission")
    return {"expected_version": 0, "snapshot_id": project.current_snapshot_id, "metadata_public": True,
            "asset_ids": [], "link_ids": [], "consent": True}


def _gallery_withdraw(world, operation, serializer, bindings):
    from apps.events.submissions.gallery_models import GalleryConsent
    consent = GalleryConsent.objects.get(event=world.objects["event"], team_id=world.objects["hackathon_team"].pk)
    return {"scope": "all", "asset_ids": [], "link_ids": [], "expected_version": consent.version}


def _claim_version(world):
    from apps.events.judging.models_prize_money import HackathonPrizeClaim
    claim = HackathonPrizeClaim.objects.filter(event=world.objects["event"], share__member=world.actor).first()
    return claim.version if claim else 0


def _prize_claim(world, operation, serializer, bindings):
    body = claim_body()
    return {"expected_version": _claim_version(world), "country": body["country"], "method": body["method"],
            "details": body["details"]}


def _prize_claim_remove(world, operation, serializer, bindings):
    return {"expected_version": _claim_version(world)}


def _prize_split(world, operation, serializer, bindings):
    award = _fresh(world, "award")
    amount = Decimal(award.prize.amount_per_winner)
    return {"expected_version": 0, "shares": [{"member_id": world.actor.pk, "amount": str(amount)}]}


def _resume_consents(world, operation, serializer, bindings):
    if operation.path.endswith("revoke/"):
        return {"expected_version": _fresh(world, "consent").version}
    sponsor, asset = _fresh(world, "sponsor"), _fresh(world, "resume_asset")
    return {"sponsor_id": sponsor.pk, "asset_id": asset.pk, "purpose": "recruiting", "consent": True,
            "disclosure_revision": sponsor.version, "expected_version": 0}


def _role_submit(world, operation, serializer, bindings):
    # The submit route applies the same current code-of-conduct acceptance a participant gives in the client.
    config = world.objects.get("hackathon_config")
    return {"coc": {"revision": config.coc_revision, "accepted": True}} if config is not None else {}


VALUES = {
    MEMBER + "presentation/": _presentation,
    MEMBER + "participant-resumes/": _resumes,
    TEAM + "assets/": _team_assets,
    TEAM + "gallery-consent/grant/": _gallery_grant,
    TEAM + "gallery-consent/withdraw/": _gallery_withdraw,
    AWARD + "claim/": _prize_claim,
    AWARD + "claim/remove/": _prize_claim_remove,
    AWARD + "split/": _prize_split,
    MEMBER + "resume-consents/": _resume_consents,
    MEMBER + "role-applications/<int:assignment_id>/submit/": _role_submit,
}
