"""Lane COMP-3 (decision 976/978): lockout/tag-out. Off by default; the machines module is its parent."""


def definitions(feature):
    return (
        feature(
            "safety.tagout", "machines", "Lockout / tag-out",
            "Tag a machine out for safety with a reason. Members see a locked-out banner and cannot book it or "
            "start a session, job or supervised session on it until a machine manager signs it off. The "
            "downtime ledger keeps the history.",
        ),
    )
