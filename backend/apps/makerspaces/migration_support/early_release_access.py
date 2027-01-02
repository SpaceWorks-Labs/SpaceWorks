"""Reconcile the data-only certification conversion using retained, dated inputs."""

from collections import defaultdict

from django.db.models import Q


CONVERSION_NOTE = "Converted from a certification when machine access grants replaced certifications."


def _historical_grants(rows, cutover):
    return rows.filter(granted_at__lte=cutover, revoked_at__isnull=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=cutover),
    )


def _qualify(required, held):
    if not required or not required <= held.keys():
        return None
    stamps = [held[key] for key in required]
    expiries = [end for _, end in stamps if end is not None]
    return max(start for start, _ in stamps), min(expiries, default=None)


def _requirements(types):
    by_type = defaultdict(lambda: (set(), set()))
    for key, type_id, service, booking in types.values_list(
        "pk", "machine_type_id", "is_required_for_service", "is_required_for_booking",
    ):
        if service:
            by_type[type_id][0].add(key)
        if booking:
            by_type[type_id][1].add(key)
    return by_type


def _member_candidates(certs, requirements, *, space_id, cutover):
    if not requirements:
        return
    rows = _historical_grants(certs, cutover).filter(
        membership__makerspace_id=space_id, membership__status="active", membership__created_at__lte=cutover,
        certification_type__makerspace_id=space_id, certification_type__machine_type_id__in=requirements,
    ).filter(Q(membership__activated_at__isnull=True) | Q(membership__activated_at__lte=cutover))
    if hasattr(certs.model._meta.get_field("membership").related_model, "track"):
        rows = rows.filter(membership__track="community")
    held = defaultdict(dict)
    for member_id, type_id, cert_id, granted, expires in rows.order_by("-granted_at", "-pk").values_list(
        "membership__user_id", "certification_type__machine_type_id", "certification_type_id",
        "granted_at", "expires_at",
    ).iterator():
        held[member_id, type_id].setdefault(cert_id, (granted, expires))
    for (member_id, type_id), stamps in held.items():
        service, booking = requirements[type_id]
        options = [option for required in (service, booking) if (option := _qualify(required, stamps))]
        if options:
            corrected = max(options, key=lambda option: (option[1] is None, option[1]))
            yield member_id, type_id, corrected, _qualify(service | booking, stamps)


def _repair_grant(grants, audit, *, space_id, member_id, type_id, corrected, old, scoped_index_repaired):
    scoped = grants.filter(member_id=member_id, machine_type_id=type_id, machine_id__isnull=True)
    local = scoped.filter(makerspace_id=space_id)
    granted, expires = corrected
    if not local.exists():
        # When both versions would qualify the member, evidence of the old global lookup is needed.
        # A matching conversion from another tenant explains the skipped grant for a built-in type.
        other_conversion = scoped.exclude(makerspace_id=space_id).filter(source="migration", note=CONVERSION_NOTE)
        if old is None or scoped_index_repaired or other_conversion.exists():
            _, created = local.get_or_create(makerspace_id=space_id, member_id=member_id, machine_type_id=type_id,
                                             revoked_at=None, machine_id=None, defaults={
                                                 "granted_at": granted, "expires_at": expires,
                                                 "source": "migration", "note": CONVERSION_NOTE,
                                             })
            if created:
                return "grants_created"
        return None

    # The old union can shorten a grant. Only change a row that still matches that exact conversion,
    # with no subsequent staff decision. A revoked or regranted record always wins over replay.
    if old is None or old[1] is None or (expires is not None and expires <= old[1]):
        return None
    if local.count() != 1:
        return None
    unchanged = local.filter(source="migration", note=CONVERSION_NOTE, granted_by_id__isnull=True,
                             revoked_at__isnull=True, granted_at=old[0], expires_at=old[1])
    row = unchanged.first()
    if row is None or audit.filter(makerspace_id=space_id, target_type="machines.machineaccessgrant",
                                   target_id=str(row.pk), action__in=("machine_access.renewed",
                                                                    "machine_access.revoked")).exists():
        return None
    if unchanged.filter(pk=row.pk).update(expires_at=expires):
        return "grant_expiries_corrected"
    return None


def repair_conversion(apps, using, cutover, schema_changes):
    """Return per-space changes. The original conversion never wrote a version marker."""
    def rows(app, name):
        return apps.get_model(app, name).objects.using(using)

    grants = rows("machines", "MachineAccessGrant")
    certs = rows("machines", "CertificationGrant")
    guests = rows("machines", "GuestCertificationGrant")
    types = rows("machines", "CertificationType").filter(is_active=True, updated_at__lte=cutover)
    audit = rows("audit", "AuditLog")
    repairs = defaultdict(lambda: defaultdict(int))
    scoped_index_repaired = any(change.endswith(".machaccess_one_live_type") for change in schema_changes)
    spaces = rows("makerspaces", "Makerspace").filter(pk__in=types.values("makerspace_id"))
    for space_id, features in spaces.values_list("pk", "enabled_features").iterator():
        space_types = types.filter(makerspace_id=space_id).filter(
            Q(machine_type__makerspace_id=space_id) | Q(machine_type__makerspace_id__isnull=True),
        )
        if "machines.certifications" in (features or ()):
            for member_id, type_id, corrected, old in _member_candidates(
                certs, _requirements(space_types), space_id=space_id, cutover=cutover,
            ):
                result = _repair_grant(grants, audit, space_id=space_id, member_id=member_id, type_id=type_id,
                                       corrected=corrected, old=old, scoped_index_repaired=scoped_index_repaired)
                if result:
                    repairs[space_id][result] += 1

        guest_rows = _historical_grants(guests, cutover).filter(
            makerspace_id=space_id, certification_type__in=space_types,
        ).order_by("pk")
        for user_id, type_id, granted, expires in guest_rows.values_list(
            "user_id", "certification_type__machine_type_id", "granted_at", "expires_at",
        ).iterator():
            stamp = (granted, expires)
            result = _repair_grant(grants, audit, space_id=space_id, member_id=user_id, type_id=type_id,
                                   corrected=stamp, old=stamp, scoped_index_repaired=scoped_index_repaired)
            if result:
                repairs[space_id][result] += 1
    return repairs
