"""File-name normalisation and holder matching for the bulk photo upload (D314c addendum).

A file name is reduced to a comparable form: directory and extension dropped, diacritics folded where that is
safe (NFKD, combining marks removed), case folded, spaces / underscores / dashes / dots treated alike. A file is
matched to a holder in this order, and the FIRST level that finds anyone decides:

  1. card number   `TNK-0042.jpg`, `tnk_0042 priya.jpg` (whole number as leading tokens of the name)
  2. email         the local part (`priya.raman.jpg` for priya.raman@x.org) or the whole address
  3. full name     `Priya Raman.jpg`, `priya_raman.jpg`, `Raman Priya.jpg` (same words, any order)

One holder at a level is a match; several are AMBIGUOUS (staff pick); none is UNMATCHED. Pure functions, no I/O.
"""
import unicodedata

_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".jfif")


def _fold(text):
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    result, latin = [], False
    for char in text:
        if unicodedata.category(char).startswith("M"):
            if not latin:
                result.append(char)
        else:
            latin = unicodedata.name(char, "").startswith("LATIN ")
            result.append(char if char.isalnum() else " ")
    return unicodedata.normalize("NFC", "".join(result))


def stem(filename):
    """The file name without directory or extension."""
    name = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if name.lower().endswith(_EXTENSIONS):
        name = name.rsplit(".", 1)[0]
    return name


def tokens(text):
    return tuple(_fold(text).split())


def collapse(text):
    return "".join(tokens(text))


def _email_forms(email):
    email = str(email or "").strip()
    if "@" not in email:
        return set()
    local = email.split("@", 1)[0]
    return {collapse(local), collapse(email)} - {""}


class HolderIndex:
    """Lookup tables over `holders` (dicts with id, name, number, email), built once per upload."""

    def __init__(self, holders):
        self.number_exact, self.number_tokens, self.email, self.name_exact, self.name_set = {}, {}, {}, {}, {}
        for holder in holders:
            hid = holder["id"]
            number = holder.get("number") or ""
            if number:
                self.number_exact.setdefault(collapse(number), set()).add(hid)
                self.number_tokens.setdefault(tokens(number), set()).add(hid)
            for form in _email_forms(holder.get("email")):
                self.email.setdefault(form, set()).add(hid)
            name_tokens = tokens(holder.get("name"))
            if name_tokens:
                self.name_exact.setdefault(name_tokens, set()).add(hid)
                self.name_set.setdefault(tuple(sorted(name_tokens)), set()).add(hid)

    def match(self, filename):
        """-> (match_kind, sorted candidate ids). match_kind is "" when nothing fits."""
        base = stem(filename)
        words = tokens(base)
        if not words:
            return "", []
        found = self.number_exact.get(collapse(base))
        for size in range(len(words), 0, -1):  # the number as the leading tokens: "tnk 0042 priya"
            found = found or self.number_tokens.get(words[:size])
        if found:
            return "number", sorted(found)
        found = self.email.get(collapse(base)) or (self.email.get(collapse(base.rsplit(".", 1)[0]))
                                                   if "@" in base else None)
        if found:
            return "email", sorted(found)
        found = self.name_exact.get(words) or self.name_set.get(tuple(sorted(words)))
        return ("name", sorted(found)) if found else ("", [])


def match_holder(row, index, by_id, taken, name):
    row.match_kind, row.candidates = index.match(name)
    if len(row.candidates) == 1:
        holder = row.candidates[0]
        row.holder_id, row.has_photo = holder, by_id[holder]["has_photo"]
        if holder in taken:  # a second photo for one holder: the first wins, the extra is skipped
            row.decision, row.error_code = "skip", "duplicate_file"
        else:
            taken.add(holder)
            row.decision = "keep" if row.has_photo else "apply"
    else:
        row.decision = "skip"


def match_status(item):
    if item.error_code == "unreadable_image" or (not item.holder_id and len(item.candidates) <= 1):
        return "unmatched"
    if not item.holder_id:
        return "ambiguous"
    return "has_photo" if item.has_photo else "matched"
