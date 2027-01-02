"""Release 2 L3: source-gate declarations for the card-engine sweeps."""


FANOUT = {
    "apps.card_designs.photos.send_due_reminders": "One photo reminder of one space, inside its skip-and-count tenant boundary.",
}


def gate_tasks(internal, exemptions, resolvers, fanout=None):
    if fanout is not None:
        fanout.update(FANOUT)
    resolvers.update({
        # One bounded chunk of one card job; the job row names its space.
        "apps.card_designs.tasks.process_card_job": ("card_designs.CardJob", 0, "makerspace_id"),
        # D314c: one background-removal attempt, and one chunk of a bulk photo batch; each row names its space.
        "apps.card_designs.tasks.process_photo_cutout": ("card_designs.CardPhotoCutout", 0, "makerspace_id"),
        "apps.card_designs.tasks.process_photo_batch": ("card_designs.CardPhotoBatch", 0, "makerspace_id"),
    })
    exemptions.update({
        "apps.card_designs.tasks.fetch_card_font_task": (
            "Platform font library: fetches one font family into the shared CardFont rows (OMITTED); "
            "no tenant row is read or written."
        ),
    })
    internal.update({
        "apps.card_designs.tasks.resume_card_jobs": (
            "Each card-job chunk reads and writes inside its job's own space; a frozen space's job waits."
        ),
        "apps.card_designs.tasks.purge_expired_card_job_results": (
            "Deletes only expired temporary result objects of each job's own space."
        ),
        "apps.card_designs.tasks.refresh_wallet_passes": (
            "Each pass is refreshed under its own space's gate; a frozen or paused space's passes wait."
        ),
        "apps.events.tasks_id_cards.reconcile_event_id_cards_task": (
            "Each event's card issue and revoke runs in that event's own space."
        ),
        "apps.card_designs.tasks.remind_photo_requests": (
            "Each reminder stamps one request in its own space and queues one notice."
        ),
    })
