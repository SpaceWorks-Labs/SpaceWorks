"""Incremental XML checks across the entire object, never a prefix-only proof."""
import re
import codecs
from xml.etree.ElementTree import XMLPullParser, ParseError

from .errors import FormatError

EAGLE_DTD = re.compile(br'<!DOCTYPE\s+eagle\s+SYSTEM\s+[\'"]eagle\.dtd[\'"]\s*>', re.I)
# The W3C SVG public DOCTYPE that PrusaSlicer, CorelDRAW and older Inkscape/Illustrator exports carry.
# Only these exact public identifiers pass: no internal subset, no entities, and expat never fetches DTDs.
SVG_DTD = re.compile(
    br'<!DOCTYPE\s+svg\s+PUBLIC\s+"-//W3C//DTD SVG 1\.[01](?: (?:Basic|Tiny))?//EN"\s+'
    br'"http://www\.w3\.org/(?:Graphics/SVG/1\.1/DTD/svg11(?:-basic|-tiny)?\.dtd|'
    br'TR/2001/REC-SVG-20010904/DTD/svg10\.dtd)"\s*>')
ALLOWED_DTD = {"eagle": EAGLE_DTD, "svg": SVG_DTD}
_SVG_BLOCKED_TAGS = {"script", "foreignobject", "style", "iframe", "object", "embed"}
_SVG_BLOCKED_NAMESPACES = ("{http://www.w3.org/1999/xhtml}", "{http://www.w3.org/1998/math/mathml}")
_SVG_SMIL_TAGS = {"set", "animate", "animatetransform", "animatemotion", "animatecolor"}
# Every way CSS can load a resource without url(), plus url() itself and CSS escapes that could hide one.
_SVG_BLOCKED_VALUES = ("javascript:", "url(", "\\", "image-set(", "@import")


def _check_svg_element(element, local):
    local_lower = local.lower()
    if local_lower in _SVG_BLOCKED_TAGS or element.tag.lower().startswith(_SVG_BLOCKED_NAMESPACES):
        raise FormatError("unsafe_svg")
    attrs = {}
    for key, value in element.attrib.items():
        attr = key.rsplit("}", 1)[-1].lower()
        attrs[attr] = value
        normalized = re.sub(r"\s", "", value).lower()
        # xml:base would turn a "#fragment" reference into an external one.
        if (attr.startswith("on") or attr == "base" or any(token in normalized for token in _SVG_BLOCKED_VALUES) or
                (attr in {"href", "src"} and not value.startswith("#"))):
            raise FormatError("unsafe_svg")
    if local_lower in _SVG_SMIL_TAGS and "attributename" in attrs:
        target = attrs["attributename"].rsplit(":", 1)[-1].strip().lower()
        if target.startswith("on") or target == "style":
            raise FormatError("unsafe_svg")
        if target in {"href", "src"}:
            items = [attrs[k].strip() for k in ("to", "from", "by") if k in attrs]
            if "values" in attrs:
                items.extend(part.strip() for part in attrs["values"].split(";"))
            if not items or any(not item.startswith("#") for item in items):
                raise FormatError("unsafe_svg")


def check_xml(reader, spec):
    parser = XMLPullParser(events=("start", "end", "pi"))
    decoder = codecs.getincrementaldecoder("utf-8")()
    root, previous, count, depth = None, b"", 0, 0
    expected = {"svg": "svg", "lightburn": "LightBurnProject", "xml": "amf",
                "ipc2581": "IPC-2581", "eagle": "eagle"}[spec.subtype]
    try:
        for chunk in reader.chunks(65536):
            # Only UTF-8 is accepted. This also excludes UTF-16 declaration bypasses.
            if b"\x00" in chunk:
                raise FormatError("unsafe_xml")
            combined = previous + chunk
            lowered = combined.lower()
            if b"<!entity" in lowered:
                raise FormatError("unsafe_xml")
            allowed = ALLOWED_DTD.get(spec.subtype)
            scrubbed = allowed.sub(b"", combined) if allowed else combined
            if re.search(br"<!doctype", scrubbed, re.I):
                # Retain incomplete declaration until its closing > has arrived.
                at = re.search(br"<!doctype", scrubbed, re.I).start()
                if b">" in scrubbed[at:] or len(scrubbed) - at > 256:
                    raise FormatError("unsafe_xml")
            previous = combined[-512:]
            parser.feed(decoder.decode(chunk))
            for event, element in parser.read_events():
                if event == "pi":
                    # <?xml-stylesheet?> loads external CSS before the first element is even seen.
                    if spec.subtype == "svg" and (element.text or "").split(None, 1)[:1] == ["xml-stylesheet"]:
                        raise FormatError("unsafe_svg")
                    continue
                if event == "end":
                    depth -= 1
                    element.clear()
                    continue
                count, depth = count + 1, depth + 1
                if count > 1_000_000 or depth > 64:
                    raise FormatError("xml_limit", 413)
                local = element.tag.rsplit("}", 1)[-1]
                root = root or local
                if root != expected:
                    raise FormatError("xml_subtype_mismatch")
                if spec.subtype == "svg":
                    _check_svg_element(element, local)
        allowed = ALLOWED_DTD.get(spec.subtype)
        if re.search(br"<!doctype", allowed.sub(b"", previous) if allowed else previous, re.I):
            raise FormatError("unsafe_xml")
        parser.feed(decoder.decode(b"", final=True))
        parser.close()
    except (ParseError, UnicodeError) as exc:
        raise FormatError("invalid_xml") from exc
    if root != expected or depth != 0:
        raise FormatError("invalid_xml")
