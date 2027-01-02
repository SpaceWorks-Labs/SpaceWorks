"""Human-readable difference between two form-v2 schemas (JOIN-B, decision 975/8). Pure; reads no model.

    diff_schemas(old, new) -> {"added": [...], "removed": [...], "moved": [...], "changed": [...], "sections": [...],
                               "settings": [...], "summary": {"added": n, ...}}

A question is the same question across versions when its stable `id` is; `moved` lists a surviving question whose
position changed, `changed` lists every field that differs (`label`, `required`, `options`, ...), reported as
`{"id", "label", "fields": {name: {"from": ..., "to": ...}}}`. The answer key of a quiz is reported as a changed
`quiz` field, so staff see that grading moved without the diff leaking it to members (members never get a diff).
"""

_IGNORED = {"id"}


def _index(questions):
    return {q["id"]: (position, q) for position, q in enumerate(questions)}


def _field_changes(old, new):
    changes = {}
    for key in sorted((set(old) | set(new)) - _IGNORED):
        if old.get(key) != new.get(key):
            changes[key] = {"from": old.get(key), "to": new.get(key)}
    return changes


def diff_schemas(old, new):
    old_q, new_q = _index((old or {}).get("questions", [])), _index((new or {}).get("questions", []))
    added = [{"id": qid, "label": q["label"], "type": q["type"]} for qid, (_, q) in new_q.items() if qid not in old_q]
    removed = [{"id": qid, "label": q["label"], "type": q["type"]} for qid, (_, q) in old_q.items() if qid not in new_q]
    kept_old = [qid for qid in old_q if qid in new_q]
    kept_new = [qid for qid in new_q if qid in old_q]
    moved = [{"id": qid, "from": kept_old.index(qid) + 1, "to": kept_new.index(qid) + 1}
             for qid in kept_new if kept_old.index(qid) != kept_new.index(qid)]
    changed = []
    for qid in kept_new:
        fields = _field_changes(old_q[qid][1], new_q[qid][1])
        if fields:
            changed.append({"id": qid, "label": new_q[qid][1]["label"], "fields": fields})
    old_s = {s["id"]: s for s in (old or {}).get("sections", [])}
    new_s = {s["id"]: s for s in (new or {}).get("sections", [])}
    sections = ([{"id": sid, "change": "added"} for sid in new_s if sid not in old_s]
                + [{"id": sid, "change": "removed"} for sid in old_s if sid not in new_s]
                + [{"id": sid, "change": "changed"} for sid in new_s if sid in old_s and old_s[sid] != new_s[sid]])
    settings = [{"field": key, "from": (old or {}).get(key), "to": (new or {}).get(key)}
                for key in ("form_id", "event_context", "quiz") if (old or {}).get(key) != (new or {}).get(key)]
    summary = {"added": len(added), "removed": len(removed), "moved": len(moved), "changed": len(changed),
               "sections": len(sections), "settings": len(settings)}
    return {"added": added, "removed": removed, "moved": moved, "changed": changed, "sections": sections,
            "settings": settings, "summary": summary, "identical": not any(summary.values())}
