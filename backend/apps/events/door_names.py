"""One rule for every door path (decision 2312): desk staff see names; a superadmin needs an open personal-data
window. Scan answers and the badge desk come back masked. The offline roster and the badge PDF are useless
masked, so those views call `require_pii_access` and are refused."""
from apps.accounts import pii_presentation


def mask_person(user, makerspace_id, row, fields=("name",)):
    """`row` with the person's `fields` masked when `user` may not see them."""
    if not pii_presentation.pii_visible(user, makerspace_id):
        pii_presentation.mask_data(row, fields)
    return row


def mask_badges(user, makerspace_id, payload):
    """The badge desk's rows: name, e-mail and form answers masked, and no photo, without a window."""
    mask_data = pii_presentation.mask_data
    if not pii_presentation.pii_visible(user, makerspace_id):
        for row in [*payload.get("badges", []), *filter(None, [payload.get("badge")])]:
            mask_data(row, ("name", "email"))
            mask_data(row.get("answers") or {}, list(row.get("answers") or {}))
            row.pop("photo", None)
    return payload
