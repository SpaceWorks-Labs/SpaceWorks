from apps.audit import services as audit


def record_item_logs(actor, action, makerspace, request, loan, *, resolutions=None, stock=None):
    if resolutions is None:
        items = [(item, item.issued_quantity) for item in request.items.select_related("product")]
    else:
        items = [(entry["item"], entry["returned"] + entry["damaged"] + entry["missing"]) for entry in resolutions]
    if not items and loan.container_id:
        audit.record(
            actor,
            action,
            makerspace=makerspace,
            target=loan.container,
            meta={
                "loan_id": loan.id,
                "request_id": request.id,
                "container_id": loan.container_id,
                "source": loan.source,
            },
        )
        return

    for item, quantity in items:
        audit.record(
            actor,
            action,
            makerspace=makerspace,
            target=item.product,
            meta={
                "loan_id": loan.id,
                "request_id": request.id,
                "product_id": item.product_id,
                "quantity": quantity,
                "source": loan.source,
                **({"item_id": item.pk, "stock": stock[item.product_id]} if stock is not None else {}),
            },
        )
